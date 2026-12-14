from concurrent.futures import ThreadPoolExecutor
from datetime import date
from queue import Queue
from threading import Barrier, Event
from time import monotonic, sleep
from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import Client
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from collaboration.models import Comment, Notification
from collaboration.websocket_security import disconnect_user_websockets
from config.asgi import application
from organizations.models import Department, DepartmentMembership, Role
from workflow.models import Blocker, Case, Task

from .models import User


def url(target, *, eligibility=False):
    name = "admin-staff-deletion-eligibility" if eligibility else "admin-staff-edit"
    return reverse(name, args=[target.pk])


def staff(name, **overrides):
    return User.objects.create_user(
        f"{name}@example.test", name=name,
        **({"approval_status": "approved", "is_active": True} | overrides),
    )


class AdminStaffDeleteTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser("root@example.test", "password", name="Root")
        cls.target = staff("target")
        cls.department = Department.objects.create(name="Delete test")
        cls.client_case = Case.objects.create(
            title="Fixture", patient_full_name="Synthetic", date_of_birth=date(1980, 1, 1),
            cni="fixture", gender=Case.Gender.MALE, lead_department=cls.department,
            created_by=cls.root, status=Case.Status.CLOSED,
        )
        cls.task = Task.objects.create(
            title="History", case=cls.client_case, assigned_department=cls.department,
            original_assigner=cls.root, current_assignee=cls.root, status=Task.Status.COMPLETED,
        )
        cls.blocker = Blocker.objects.create(
            task=cls.task, reason="Fixture", reported_by=cls.root, status=Blocker.Status.RESOLVED,
        )

    def setUp(self):
        self.client.force_authenticate(self.root)

    def test_authorization_and_target_exclusion(self):
        for role_name in ("Administrator", "Doctor", "Nurse"):
            actor = staff(role_name)
            DepartmentMembership.objects.create(
                department=self.department, user=actor, role=Role.objects.get(name=role_name)
            )
            self.client.force_authenticate(actor)
            self.assertEqual(self.client.get(url(self.target, eligibility=True)).status_code, 403)
            self.assertEqual(self.client.delete(url(self.target)).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.delete(url(self.target)).status_code, 403)
        self.client.force_authenticate(self.root)
        for status in ("pending", "rejected"):
            target = staff(status, approval_status=status)
            self.assertEqual(self.client.get(url(target, eligibility=True)).status_code, 404)
            self.assertEqual(self.client.delete(url(target)).status_code, 404)
        self.assertEqual(self.client.delete(url(self.root)).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.target.pk).exists())

    def assert_blocked(self, target, code):
        preflight = self.client.get(url(target, eligibility=True))
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(preflight.data["eligible"], False)
        self.assertEqual(preflight.data["code"], code)
        with self.captureOnCommitCallbacks() as callbacks:
            response = self.client.delete(url(target))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data, preflight.data)
        self.assertEqual(callbacks, [])
        self.assertTrue(User.objects.filter(pk=target.pk).exists())

    def test_protects_superuser_and_administrator_in_inactive_department(self):
        root = User.objects.create_superuser("other@example.test", "password", name="Other")
        self.assert_blocked(root, "superuser")
        self.department.is_active = False
        self.department.save(update_fields=["is_active"])
        membership = DepartmentMembership.objects.create(
            department=self.department, user=self.target, role=Role.objects.get(name="Administrator"),
        )
        self.assert_blocked(self.target, "department_administrator")
        rows = self.client.get(reverse("staff-list")).data
        self.assertTrue(next(row["can_request_delete"] for row in rows if row["id"] == self.target.pk))
        self.assertFalse(next(row["can_request_delete"] for row in rows if row["id"] == root.pk))
        self.assertTrue(DepartmentMembership.objects.filter(pk=membership.pk).exists())

    def test_all_protected_workflow_references_in_every_status(self):
        for model, record, fields, statuses, code in (
            (Case, self.client_case, ("created_by", "closed_by"), Case.Status.values, "protected_case"),
            (Task, self.task, ("original_assigner", "current_assignee"), Task.Status.values, "protected_task"),
            (Blocker, self.blocker, ("reported_by", "resolver_user", "resolved_by"), Blocker.Status.values, "protected_blocker"),
        ):
            for field in fields:
                for status in statuses:
                    with self.subTest(model=model, field=field, status=status):
                        rows = model.objects.filter(pk=record.pk)
                        rows.update(status=status, **{field: self.target})
                        self.assert_blocked(self.target, code)
                        rows.update(**{field: getattr(record, field)})

    def test_deletes_active_and_inactive_staff_and_preserves_comments(self):
        inactive = staff("inactive", is_active=False)
        for target in (self.target, inactive):
            with self.subTest(active=target.is_active):
                DepartmentMembership.objects.create(
                    department=self.department, user=target, role=Role.objects.get(name="Nurse"),
                )
                notification = Notification.objects.create(recipient=target, message="Personal")
                comment = Comment.objects.create(
                    author=target, case=self.client_case, content="Keep this comment.",
                )
                with self.captureOnCommitCallbacks() as callbacks:
                    self.assertEqual(self.client.delete(url(target)).status_code, 204)
                self.assertEqual(len(callbacks), 1)
                self.assertFalse(User.objects.filter(pk=target.pk).exists())
                self.assertFalse(DepartmentMembership.objects.filter(user=target).exists())
                self.assertFalse(Notification.objects.filter(pk=notification.pk).exists())
                comment.refresh_from_db()
                self.assertIsNone(comment.author_id)
                self.assertEqual(comment.content, "Keep this comment.")

    def test_stale_eligibility_and_rollback_discard_disconnect_callback(self):
        self.assertTrue(self.client.get(url(self.target, eligibility=True)).data["eligible"])
        Case.objects.filter(pk=self.client_case.pk).update(closed_by=self.target)
        self.assert_blocked(self.target, "protected_case")
        Case.objects.filter(pk=self.client_case.pk).update(closed_by=None)
        membership = DepartmentMembership.objects.create(
            department=self.department, user=self.target, role=Role.objects.get(name="Nurse"),
        )

        def fail_after_enqueue(pk):
            self.assertEqual(pk, self.target.pk)
            disconnect_user_websockets(pk)
            raise RuntimeError("Rollback")

        with self.captureOnCommitCallbacks() as callbacks:
            with patch("accounts.views.disconnect_user_websockets", side_effect=fail_after_enqueue):
                with self.assertRaisesMessage(RuntimeError, "Rollback"):
                    self.client.delete(url(self.target))
        self.assertEqual(callbacks, [])
        self.assertTrue(User.objects.filter(pk=self.target.pk).exists())
        self.assertTrue(DepartmentMembership.objects.filter(pk=membership.pk).exists())

    def test_foreign_key_conflict_rolls_back_changes(self):
        membership = DepartmentMembership.objects.create(
            department=self.department, user=self.target, role=Role.objects.get(name="Nurse"),
        )

        class ForeignKeyConflict(Exception):
            sqlstate = "23503"

        def conflict(user):
            DepartmentMembership.objects.filter(user=user).delete()
            raise IntegrityError("Foreign key conflict") from ForeignKeyConflict()

        with self.captureOnCommitCallbacks() as callbacks:
            with patch.object(User, "delete", conflict):
                response = self.client.delete(url(self.target))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "concurrent_reference")
        self.assertTrue(DepartmentMembership.objects.filter(pk=membership.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.target.pk).exists())
        self.assertEqual(callbacks, [])

    def test_delete_requires_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.root)
        self.assertEqual(client.delete(url(self.target)).status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.target.pk).exists())


class AdminStaffDeletionTransactionTests(APITransactionTestCase):
    def setUp(self):
        self.root = User.objects.create_superuser("root@example.test", "password", name="Root")
        self.target = staff("target")

    def test_two_concurrent_deletions_only_succeed_once(self):
        other = User.objects.create_superuser("other@example.test", "password", name="Other")
        barrier = Barrier(2)

        def delete(actor):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(actor)
                barrier.wait(timeout=10)
                return client.delete(url(self.target)).status_code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(delete, user) for user in (self.root, other)]
            self.assertCountEqual([result.result(timeout=15) for result in results], [204, 404])

    def test_shared_superuser_task_assignment_before_delete(self):
        self.assert_shared_superuser_assignment("delete", 409, "target")

    def test_shared_superuser_task_assignment_before_edit(self):
        self.assert_shared_superuser_assignment("edit", 200, "Renamed")

    def assert_shared_superuser_assignment(self, action, expected, final_name):
        department = Department.objects.create(name="Shared administrator")
        nurse, _ = Role.objects.get_or_create(name="Nurse")
        for user in (self.root, self.target):
            DepartmentMembership.objects.create(user=user, department=department, role=nurse)
        case = Case.objects.create(
            title="Fixture", patient_full_name="Synthetic", date_of_birth=date(1980, 1, 1),
            cni="fixture", gender=Case.Gender.MALE, lead_department=department,
            created_by=self.root,
        )
        assignment_ready = Queue()
        action_started = Queue()
        release_assignment = Event()

        def worker_client():
            close_old_connections()
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '15s'")
                cursor.execute("SELECT pg_backend_pid()")
                pid = cursor.fetchone()[0]
            client = APIClient()
            client.force_authenticate(self.root)
            return client, pid

        def assign():
            try:
                client, pid = worker_client()
                with transaction.atomic():
                    response = client.post(reverse("task-list-create"), {
                        "case": case.pk, "title": "Concurrent assignment",
                        "assigned_department": department.pk, "current_assignee": self.target.pk,
                    }, format="json")
                    self.assertEqual(response.status_code, 201)
                    assignment_ready.put(pid)
                    self.assertTrue(release_assignment.wait(timeout=15))
                return response
            finally:
                connection.close()

        def mutate():
            try:
                client, pid = worker_client()
                action_started.put(pid)
                if action == "delete":
                    return client.delete(url(self.target))
                return client.patch(url(self.target), {"name": "Renamed"}, format="json")
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            assignment = pool.submit(assign)
            try:
                owner = assignment_ready.get(timeout=10)
                mutation = pool.submit(mutate)
                waiter = action_started.get(timeout=10)
                self.assertNotEqual(owner, waiter)
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_blocking_pids(%s)", [waiter])
                        if owner in cursor.fetchone()[0]:
                            break
                    sleep(0.02)
                else:
                    self.fail("The staff operation did not wait for the assignment lock.")
            finally:
                release_assignment.set()
            self.assertEqual(assignment.result(timeout=15).status_code, 201)
            response = mutation.result(timeout=15)
        self.assertEqual(response.status_code, expected)
        if action == "delete":
            self.assertEqual(response.data["code"], "protected_task")
        self.target.refresh_from_db()
        self.assertEqual(self.target.name, final_name)
        task = Task.objects.get(case=case)
        self.assertEqual(task.original_assigner_id, self.root.pk)
        self.assertEqual(task.current_assignee_id, self.target.pk)
        self.assertEqual(Notification.objects.filter(recipient=self.target).count(), 1)

    def test_committed_delete_revokes_existing_sessions_and_both_redis_sockets(self):
        department = Department.objects.create(name="Socket department")
        nurse, _ = Role.objects.get_or_create(name="Nurse")
        other = staff("other")
        for user in (self.target, other):
            DepartmentMembership.objects.create(user=user, department=department, role=nurse)

        def session(user):
            client = Client()
            client.force_login(user)
            cookie = client.cookies[settings.SESSION_COOKIE_NAME].value
            return client, [
                (b"origin", b"http://testserver"),
                (b"cookie", f"{settings.SESSION_COOKIE_NAME}={cookie}".encode()),
            ]

        session_client, target_headers = session(self.target)
        _, other_headers = session(other)

        @database_sync_to_async
        def deletion(*, blocked):
            if blocked:
                Case.objects.create(
                    title="Blocking", patient_full_name="Synthetic", date_of_birth=date(1980, 1, 1),
                    cni="fixture", gender=Case.Gender.MALE,
                    lead_department=department, created_by=self.target,
                )
            else:
                Case.objects.filter(created_by=self.target).update(created_by=self.root)
            client = APIClient()
            client.force_authenticate(self.root)
            return client.delete(url(self.target)).status_code

        async def verify_sockets():
            paths = ("/ws/notifications/", "/ws/analytics/")
            sockets = [WebsocketCommunicator(application, path, headers=headers)
                       for headers in (target_headers, other_headers) for path in paths]
            for socket in sockets:
                self.assertTrue((await socket.connect())[0])
            try:
                self.assertEqual(await deletion(blocked=True), 409)
                for socket in sockets:
                    self.assertTrue(await socket.receive_nothing(timeout=0.15))
                self.assertEqual(await deletion(blocked=False), 204)
                for socket in sockets[:2]:
                    self.assertEqual((await socket.receive_output(timeout=3))["code"], 4403)
                layer = get_channel_layer()
                await layer.group_send(f"user.{other.pk}", {
                    "type": "notification.message", "message": "Still connected",
                })
                await layer.group_send(f"analytics.department.{department.pk}", {
                    "type": "analytics.updated",
                })
                self.assertEqual((await sockets[2].receive_json_from(timeout=3))["message"], "Still connected")
                self.assertEqual((await sockets[3].receive_json_from(timeout=3))["type"], "analytics.updated")
            finally:
                for socket in sockets:
                    await socket.disconnect()

        self.assertEqual(session_client.get(reverse("me")).status_code, 200)
        async_to_sync(verify_sockets)()
        self.assertEqual(session_client.get(reverse("me")).status_code, 403)
