"""CareFlow final integration suite (workflow, notifications, analytics, sockets).
Place in backend/workflow/test_careflow_final.py. Run with Django's test runner.
Uses a separate test database, real authorization and ORM; no production changes.
In-memory Channels handles most tests; an isolated Redis integration test
exercises real authenticated ASGI delivery. Browser transport needs a smoke test.
PostgreSQL concurrency tests use committed fixtures and separate connections.
"""
import csv
import io
from copy import deepcopy
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connection, connections, transaction
from django.conf import settings
from django.test import Client, TransactionTestCase, override_settings, tag
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient, APITestCase

from analytics.broadcast import broadcast_analytics_update
from analytics.consumers import AnalyticsConsumer
from collaboration.consumers import NotificationConsumer
from collaboration.models import Comment, Notification
from collaboration.services.events import handle_event
from organizations.models import Department, DepartmentMembership, Role
from workflow.models import Blocker, Case, Task
from workflow import services

MEMORY_CHANNELS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
FAST_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CONFIGURED_CHANNELS = deepcopy(settings.CHANNEL_LAYERS)


class Fixtures:
    @classmethod
    def build(cls):
        cls.a = Department.objects.create(name="Final Emergency")
        cls.b = Department.objects.create(name="Final Radiology")
        cls.c = Department.objects.create(name="Final Laboratory")
        User = get_user_model()

        def user(name, department=None, role="Doctor", active=True, approval="approved"):
            obj = User.objects.create_user(email=f"final.{name}@example.test", name=name,
                password="Test-password-42!", is_active=active, approval_status=approval)
            if department is not None:
                r, _ = Role.objects.get_or_create(name=role)
                DepartmentMembership.objects.create(user=obj, department=department, role=r)
            return obj

        cls.doctor = user("doctor", cls.a)
        cls.peer = user("peer", cls.a)
        cls.nurse = user("nurse", cls.b, "Nurse")
        cls.next = user("next", cls.c, "Nurse")
        cls.backup = user("backup", cls.b, "Nurse")
        cls.admin = user("admin", cls.b, "Administrator")
        cls.lead_admin = user("leadadmin", cls.a, "Administrator")
        cls.outsider = user("outsider")
        cls.inactive = user("inactive", cls.b, active=False)
        cls.pending = user("pending", cls.b, approval="pending")
        cls.rejected = user("rejected", cls.b, approval="rejected")
        cls.case = cls.make_case(cls.doctor, cls.a)

    @staticmethod
    def make_case(creator, department, **kwargs):
        data = dict(patient_full_name="Synthetic Patient", date_of_birth=date(1990, 1, 1),
                    cni="FINAL-TEST", gender=Case.Gender.FEMALE, title="Final case",
                    lead_department=department, created_by=creator)
        data.update(kwargs)
        return Case.objects.create(**data)

    def task(self, **kwargs):
        data = dict(case=self.case, title="Final task", original_assigner=self.doctor,
                    current_assignee=self.nurse, assigned_department=self.b)
        data.update(kwargs)
        return Task.objects.create(**data)

    def task_data(self, **kwargs):
        data = dict(case=self.case, title="New task", current_assignee=self.nurse,
                    assigned_department=self.b)
        data.update(kwargs)
        return data

    def case_data(self, **kwargs):
        data = dict(patient_full_name="Synthetic New Patient", date_of_birth=date(1994, 1, 1),
                    cni="FINAL-NEW", gender="male", title="New case", lead_department=self.a,
                    first_task=dict(title="First task", current_assignee=self.nurse,
                                    assigned_department=self.b))
        data.update(kwargs)
        return data

    def assert_notifications(self, *expected):
        # Exact multiset: catches missing, duplicate, misdirected and extra messages.
        self.assertCountEqual(list(Notification.objects.values_list("recipient_id", "message")),
                              [(u.pk, message) for u, message in expected])

    def clear_notifications(self):
        Notification.objects.all().delete()

    def api(self, user, method, name, data=None, **kwargs):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        url = reverse(name, kwargs=kwargs or None)
        if method == "get":
            return client.get(url, data or {})
        return getattr(client, method)(url, data or {}, format="json")

    def assert_status(self, response, expected):
        self.assertEqual(response.status_code, expected, getattr(response, "data", response.content))
        return response


@override_settings(CHANNEL_LAYERS=MEMORY_CHANNELS, PASSWORD_HASHERS=FAST_HASHERS,
                   ALLOWED_HOSTS=["testserver", "localhost"])
class FinalWorkflowTests(Fixtures, APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.build()

    def test_create_case_api_first_task_and_notification(self):
        data = self.case_data()
        data["lead_department"] = self.a.pk
        data["date_of_birth"] = "1994-01-01"
        data["first_task"].update(current_assignee=self.nurse.pk, assigned_department=self.b.pk)
        response = self.assert_status(self.api(self.doctor, "post", "case-list-create", data), 201)
        case = Case.objects.get(pk=response.data["id"])
        task = case.tasks.get()
        self.assertEqual((case.created_by_id, task.original_assigner_id, task.current_assignee_id),
                         (self.doctor.pk, self.doctor.pk, self.nurse.pk))
        self.assertEqual(task.status, Task.Status.ASSIGNED)
        self.assert_notifications((self.nurse, f"Task {task.pk} was assigned to you."))

    def test_create_case_rollback_when_first_task_forbidden(self):
        count = Case.objects.count()
        data = self.case_data(first_task=dict(title="Invalid", current_assignee=self.pending,
                                              assigned_department=self.b))
        with self.assertRaises(PermissionDenied):
            services.create_case(self.doctor, data)
        self.assertEqual(Case.objects.count(), count)
        self.assertFalse(Task.objects.exists())
        self.assert_notifications()

    def test_create_case_rollback_on_notification_failure(self):
        count = Case.objects.count()
        with patch("workflow.services.handle_event", side_effect=RuntimeError("simulated failure")):
            with self.assertRaises(RuntimeError):
                services.create_case(self.doctor, self.case_data())
        self.assertEqual(Case.objects.count(), count)
        self.assertFalse(Task.objects.exists())
        self.assert_notifications()

    def test_create_task_cross_department_and_denied_targets(self):
        for recipient in (self.pending, self.rejected, self.inactive, self.outsider, self.next):
            with self.subTest(recipient=recipient.pk), self.assertRaises(PermissionDenied):
                services.create_task(self.doctor, self.task_data(current_assignee=recipient))
        with self.assertRaises(PermissionDenied):
            services.create_task(self.nurse, self.task_data())
        self.assertFalse(Task.objects.exists())
        self.assert_notifications()
        task = services.create_task(self.doctor, self.task_data())
        self.assertEqual(task.assigned_department_id, self.b.pk)
        self.assert_notifications((self.nurse, f"Task {task.pk} was assigned to you."))

    def test_department_stops_accepting_new_tasks_but_existing_task_can_progress(self):
        task = self.task()
        Department.objects.filter(pk=self.b.pk).update(accepts_new_tasks=False)
        with self.assertRaises(PermissionDenied):
            services.create_task(self.doctor, self.task_data())
        services.start_task(self.nurse, task.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.IN_PROGRESS)
        self.assert_notifications((self.doctor, f"Task {task.pk} has been started."))

    def test_full_lifecycle_api_and_notifications(self):
        task = self.task()
        self.assert_status(self.api(self.nurse, "post", "task-start", task_id=task.pk), 200)
        self.assert_status(self.api(self.nurse, "patch", "task-detail", {"title": "Updated"}, task_id=task.pk), 200)
        self.assert_status(self.api(self.nurse, "post", "task-complete", task_id=task.pk), 200)
        self.assert_status(self.api(self.peer, "post", "case-close", case_id=self.case.pk), 200)
        task.refresh_from_db()
        self.case.refresh_from_db()
        self.assertEqual((task.title, task.status, self.case.status, self.case.closed_by_id),
                         ("Updated", Task.Status.COMPLETED, Case.Status.CLOSED, self.peer.pk))
        self.assertIsNotNone(task.started_at)
        self.assertIsNotNone(task.completed_at)
        self.assertIsNotNone(self.case.completed_at)
        self.assertLessEqual(task.started_at, task.completed_at)
        self.assert_notifications((self.doctor, f"Task {task.pk} has been started."),
            (self.doctor, f"Task {task.pk} has been updated."),
            (self.doctor, f"Task {task.pk} has been completed."),
            (self.doctor, f"Case {self.case.pk} has been completed."))

    def test_start_complete_update_permission_and_terminal_state(self):
        task = self.task()
        for action in (services.start_task, services.complete_task):
            with self.assertRaises(PermissionDenied):
                action(self.doctor, task.pk)
        with self.assertRaises(PermissionDenied):
            services.update_task(self.doctor, task.pk, {"title": "Forbidden"})
        self.assert_notifications()
        services.start_task(self.nurse, task.pk)
        with self.assertRaises(PermissionDenied):
            services.start_task(self.nurse, task.pk)
        services.complete_task(self.nurse, task.pk)
        self.clear_notifications()
        for action in (services.start_task, services.complete_task, services.cancel_task):
            with self.assertRaises(PermissionDenied):
                action(self.doctor if action is services.cancel_task else self.nurse, task.pk)
        with self.assertRaises(PermissionDenied):
            services.update_task(self.nurse, task.pk, {"title": "Late"})
        self.assert_notifications()

    def test_case_update_recipients_dedup_active_and_eligible_only(self):
        self.task(); self.task(status=Task.Status.IN_PROGRESS)
        self.task(current_assignee=self.next, assigned_department=self.c, status=Task.Status.BLOCKED)
        self.task(current_assignee=self.backup, status=Task.Status.COMPLETED)
        self.task(current_assignee=self.admin, status=Task.Status.CANCELLED)
        self.task(current_assignee=self.inactive); self.task(current_assignee=self.pending)
        self.task(current_assignee=self.rejected)
        self.task(current_assignee=self.peer, assigned_department=self.a)
        self.task(current_assignee=self.doctor, assigned_department=self.a)
        other = self.make_case(self.peer, self.a)
        self.task(case=other, current_assignee=self.outsider)
        self.assert_status(self.api(self.peer, "patch", "case-details", {"priority": "urgent"}, case_id=self.case.pk), 200)
        self.case.refresh_from_db()
        self.assertEqual(self.case.priority, "urgent")
        message = f"Case {self.case.pk} has been updated."
        self.assert_notifications((self.doctor, message), (self.nurse, message), (self.next, message))

    def test_case_update_creator_actor_excluded_and_spoofed_fields_ignored(self):
        self.task()
        response = self.api(self.doctor, "patch", "case-details", {"title": "Safe", "lead_department": self.c.pk,
                    "created_by": self.peer.pk, "status": "closed"}, case_id=self.case.pk)
        self.assert_status(response, 200)
        self.case.refresh_from_db()
        self.assertEqual((self.case.title, self.case.lead_department_id, self.case.created_by_id, self.case.status),
                         ("Safe", self.a.pk, self.doctor.pk, Case.Status.OPEN))
        self.assert_notifications((self.nurse, f"Case {self.case.pk} has been updated."))

    def test_denied_case_update_no_mutation_or_notification(self):
        self.task()
        self.assert_status(self.api(self.nurse, "patch", "case-details", {"title": "Forbidden"}, case_id=self.case.pk), 403)
        self.assert_status(self.api(self.doctor, "patch", "case-details", {"priority": "invalid"}, case_id=self.case.pk), 400)
        self.case.refresh_from_db()
        self.assertEqual(self.case.title, "Final case")
        self.assert_notifications()

    def test_case_update_partial_notification_failure_rolls_back_everything(self):
        self.task(); self.task(current_assignee=self.next, assigned_department=self.c)
        calls = []
        def fail_second(**kwargs):
            calls.append(kwargs)
            if len(calls) == 2:
                raise RuntimeError("second notification failed")
            return handle_event(**kwargs)
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            with patch("workflow.services.handle_event", side_effect=fail_second):
                with self.assertRaises(RuntimeError):
                    services.update_case(self.doctor, self.case.pk, {"title": "Rollback"})
        self.assertEqual(len(calls), 2)
        self.assertEqual(callbacks, [])
        self.case.refresh_from_db()
        self.assertEqual(self.case.title, "Final case")
        self.assert_notifications()

    def test_update_task_filters_inactive_or_self_assigner(self):
        task = self.task(original_assigner=self.inactive)
        services.update_task(self.nurse, task.pk, {"title": "Changed"})
        own = self.task(original_assigner=self.nurse)
        services.update_task(self.nurse, own.pk, {"title": "Own update"})
        task.refresh_from_db(); own.refresh_from_db()
        self.assertEqual((task.title, own.title), ("Changed", "Own update"))
        self.assert_notifications()

    def test_update_task_rollback_and_spoof_protection(self):
        task = self.task()
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            with patch("workflow.services.handle_event", side_effect=RuntimeError("failure")):
                with self.assertRaises(RuntimeError):
                    services.update_task(self.nurse, task.pk, {"title": "Rollback"})
        self.assertEqual(callbacks, [])
        task.refresh_from_db()
        self.assertEqual(task.title, "Final task")
        self.assert_status(self.api(self.nurse, "patch", "task-detail", {"title": "Valid", "status": "completed",
            "current_assignee": self.next.pk, "assigned_department": self.c.pk}, task_id=task.pk), 200)
        task.refresh_from_db()
        self.assertEqual((task.status, task.current_assignee_id, task.assigned_department_id),
                         (Task.Status.ASSIGNED, self.nurse.pk, self.b.pk))
        self.assert_notifications((self.doctor, f"Task {task.pk} has been updated."))

    def test_reassign_by_original_assigner_both_recipients_and_old_access_revoked(self):
        task = self.task()
        self.assert_status(self.api(self.doctor, "post", "task-reassign", {"current_assignee": self.next.pk,
            "assigned_department": self.c.pk}, task_id=task.pk), 200)
        task.refresh_from_db()
        self.assertEqual((task.current_assignee_id, task.assigned_department_id, task.original_assigner_id),
                         (self.next.pk, self.c.pk, self.doctor.pk))
        message = f"Task {task.pk} has been reassigned."
        self.assert_notifications((self.nurse, message), (self.next, message))
        with self.assertRaises(PermissionDenied):
            services.start_task(self.nurse, task.pk)
        services.start_task(self.next, task.pk)

    def test_reassign_by_current_assignee_excludes_actor(self):
        task = self.task()
        services.reassign_task(self.nurse, task.pk, {"current_assignee": self.backup})
        task.refresh_from_db()
        self.assertEqual(task.current_assignee_id, self.backup.pk)
        self.assert_notifications((self.backup, f"Task {task.pk} has been reassigned."))

    def test_reassign_rejects_same_ineligible_wrong_department_and_outsider(self):
        task = self.task()
        for actor, recipient in ((self.doctor, self.nurse), (self.doctor, self.inactive),
                                 (self.doctor, self.next), (self.outsider, self.backup)):
            with self.subTest(actor=actor.pk, recipient=recipient.pk), self.assertRaises(PermissionDenied):
                services.reassign_task(actor, task.pk, {"current_assignee": recipient})
        task.refresh_from_db()
        self.assertEqual(task.current_assignee_id, self.nurse.pk)
        self.assert_notifications()

    def test_reassign_failure_rolls_back_assignment_and_first_notification(self):
        task = self.task()
        calls = []
        def fail_second(**kwargs):
            calls.append(kwargs)
            if len(calls) == 2:
                raise RuntimeError("failed")
            return handle_event(**kwargs)
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            with patch("workflow.services.handle_event", side_effect=fail_second):
                with self.assertRaises(RuntimeError):
                    services.reassign_task(self.doctor, task.pk, {"current_assignee": self.next, "assigned_department": self.c})
        task.refresh_from_db()
        self.assertEqual((task.current_assignee_id, task.assigned_department_id), (self.nurse.pk, self.b.pk))
        self.assertEqual(len(calls), 2)
        self.assertEqual(callbacks, [])
        self.assert_notifications()

    def test_exceptional_reassign_inactive_old_assignee_only_new_notified(self):
        task = self.task(current_assignee=self.inactive)
        self.assert_status(self.api(self.admin, "post", "task-exceptional-reassign", {"current_assignee": self.backup.pk,
            "reason": "Inactive account"}, task_id=task.pk), 200)
        task.refresh_from_db()
        self.assertEqual(task.current_assignee_id, self.backup.pk)
        self.assert_notifications((self.backup, f"Task {task.pk} has been reassigned."))

    def test_exceptional_reassign_membership_lost_both_active_users_notified(self):
        task = self.task()
        DepartmentMembership.objects.filter(user=self.nurse, department=self.b).delete()
        services.exceptionally_reassign_task(self.admin, task.pk, {"current_assignee": self.backup, "reason": "Membership removed"})
        task.refresh_from_db()
        self.assertEqual(task.current_assignee_id, self.backup.pk)
        message = f"Task {task.pk} has been reassigned."
        self.assert_notifications((self.nurse, message), (self.backup, message))

    def test_exceptional_reassign_rejects_healthy_assignee_wrong_admin_and_blank_reason(self):
        task = self.task()
        data = {"current_assignee": self.backup, "reason": "Recovery"}
        with self.assertRaises(PermissionDenied):
            services.exceptionally_reassign_task(self.admin, task.pk, data)
        DepartmentMembership.objects.filter(user=self.nurse, department=self.b).delete()
        with self.assertRaises(PermissionDenied):
            services.exceptionally_reassign_task(self.lead_admin, task.pk, data)
        with self.assertRaises(PermissionDenied):
            services.exceptionally_reassign_task(self.admin, task.pk, dict(data, reason="  "))
        task.refresh_from_db()
        self.assertEqual(task.current_assignee_id, self.nurse.pk)
        self.assert_notifications()

    def test_normal_cancel_and_case_close_rules(self):
        task = self.task()
        with self.assertRaises(PermissionDenied):
            services.close_case(self.doctor, self.case.pk)
        with self.assertRaises(PermissionDenied):
            services.cancel_task(self.nurse, task.pk)
        services.cancel_task(self.doctor, task.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.CANCELLED)
        self.assertIsNotNone(task.cancelled_at)
        self.assert_notifications((self.nurse, f"Task {task.pk} has been cancelled."))
        services.close_case(self.doctor, self.case.pk)
        self.case.refresh_from_db()
        self.assertEqual(self.case.status, Case.Status.CLOSED)
        with self.assertRaises(PermissionDenied):
            services.create_task(self.doctor, self.task_data())
        with self.assertRaises(PermissionDenied):
            services.update_case(self.doctor, self.case.pk, {"title": "Closed"})

    def test_exceptional_cancel_after_assigner_membership_lost(self):
        task = self.task()
        data = {"reason": "Membership removed"}
        with self.assertRaises(PermissionDenied):
            services.exceptionally_cancel_task(self.lead_admin, task.pk, data)
        DepartmentMembership.objects.filter(user=self.doctor, department=self.a).delete()
        with self.assertRaises(PermissionDenied):
            services.exceptionally_cancel_task(self.admin, task.pk, data)
        self.assert_status(self.api(self.lead_admin, "post", "task-exceptional-cancel", data, task_id=task.pk), 200)
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.CANCELLED)
        self.assert_notifications((self.nurse, f"Task {task.pk} has been cancelled."))

    def test_multiple_blockers_restore_original_status_only_after_last_resolution(self):
        for initial in (Task.Status.ASSIGNED, Task.Status.IN_PROGRESS):
            with self.subTest(initial=initial):
                task = self.task(status=initial)
                self.clear_notifications()
                first = services.report_blocker(user=self.nurse, task_id=task.pk, reason="First")
                second = services.report_blocker(user=self.nurse, task_id=task.pk, reason="Second")
                task.refresh_from_db()
                self.assertEqual((task.status, task.previous_status), (Task.Status.BLOCKED, initial))
                with self.assertRaises(PermissionDenied):
                    services.resolve_blocker(user=self.doctor, blocker_id=first.pk)
                with self.assertRaises(PermissionDenied):
                    services.complete_task(self.nurse, task.pk)
                with self.assertRaises(PermissionDenied):
                    services.cancel_task(self.doctor, task.pk)
                services.resolve_blocker(user=self.nurse, blocker_id=first.pk)
                task.refresh_from_db()
                self.assertEqual(task.status, Task.Status.BLOCKED)
                services.resolve_blocker(user=self.nurse, blocker_id=second.pk)
                task.refresh_from_db(); first.refresh_from_db(); second.refresh_from_db()
                self.assertEqual((task.status, task.previous_status), (initial, None))
                for b in (first, second):
                    self.assertEqual((b.status, b.resolved_by_id), (Blocker.Status.RESOLVED, self.nurse.pk))
                    self.assertIsNotNone(b.resolved_at)
                with self.assertRaises(PermissionDenied):
                    services.resolve_blocker(user=self.nurse, blocker_id=second.pk)
                self.assert_notifications(*[(self.doctor, f"Blocker {b.pk} has been {event}.")
                    for b in (first, second) for event in ("reported", "resolved")])

    def test_blocker_api_permissions_and_can_resolve_changes_after_reassignment(self):
        task = self.task()
        self.assert_status(self.api(self.doctor, "post", "task-blocker-list-create", {"reason": "Forbidden"}, task_id=task.pk), 403)
        result = self.assert_status(self.api(self.nurse, "post", "task-blocker-list-create", {"reason": "Missing equipment"}, task_id=task.pk), 201)
        b_id = result.data["id"]
        self.assertTrue(result.data["can_resolve"])
        services.reassign_task(self.doctor, task.pk, {"current_assignee": self.backup})
        old = self.assert_status(self.api(self.nurse, "get", "blocker-detail", blocker_id=b_id), 200)
        new = self.assert_status(self.api(self.backup, "get", "blocker-detail", blocker_id=b_id), 200)
        self.assertFalse(old.data["can_resolve"]); self.assertTrue(new.data["can_resolve"])
        self.assert_status(self.api(self.nurse, "post", "blocker-resolve", blocker_id=b_id), 403)
        self.assert_status(self.api(self.backup, "post", "blocker-resolve", blocker_id=b_id), 200)
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.ASSIGNED)
        self.assert_notifications((self.doctor, f"Blocker {b_id} has been reported."),
            (self.doctor, f"Blocker {b_id} has been resolved."),
            (self.nurse, f"Task {task.pk} has been reassigned."), (self.backup, f"Task {task.pk} has been reassigned."))

    def test_invalid_previous_status_rolls_back_blocker_resolution(self):
        task = self.task(status=Task.Status.BLOCKED, previous_status=None)
        blocker = Blocker.objects.create(task=task, reason="Broken fixture", reported_by=self.nurse)
        with self.assertRaises(ValidationError):
            services.resolve_blocker(user=self.nurse, blocker_id=blocker.pk)
        blocker.refresh_from_db(); task.refresh_from_db()
        self.assertEqual((blocker.status, blocker.resolved_at, task.status), (Blocker.Status.OPEN, None, Task.Status.BLOCKED))
        self.assert_notifications()

    def test_comment_and_notification_api_end_to_end(self):
        self.task(); self.task()
        self.task(current_assignee=self.next, assigned_department=self.c)
        self.task(current_assignee=self.backup, status=Task.Status.COMPLETED)
        response = self.assert_status(self.api(self.doctor, "post", "case-comments", {"content": "  Synthetic update  ",
            "author": self.peer.pk}, case_id=self.case.pk), 201)
        comment = Comment.objects.get(pk=response.data["id"])
        self.assertEqual((comment.author_id, comment.content), (self.doctor.pk, "Synthetic update"))
        message = f"A new comment was added to case {self.case.pk}."
        self.assert_notifications((self.nurse, message), (self.next, message))
        inbox = self.assert_status(self.api(self.nurse, "get", "notification_list"), 200).data["notifications"]
        self.assertEqual(len(inbox), 1)
        n_id = inbox[0]["id"]
        self.assert_status(self.api(self.next, "patch", "read_notification", notification_id=n_id), 404)
        for _ in range(2):
            self.assert_status(self.api(self.nurse, "patch", "read_notification", notification_id=n_id), 200)
        self.assertTrue(Notification.objects.get(pk=n_id).is_read)
        self.assertFalse(Notification.objects.get(recipient=self.next).is_read)
        self.assert_notifications((self.nurse, message), (self.next, message))

    def test_comment_validation_closed_case_and_unsupported_delete(self):
        self.task()
        for payload in ({}, {"content": " "}, {"content": None}, {"content": "a" * 201}):
            self.assert_status(self.api(self.nurse, "post", "case-comments", payload, case_id=self.case.pk), 400)
        self.assertFalse(Comment.objects.exists())
        self.assert_notifications()
        self.assert_status(self.api(self.nurse, "post", "case-comments", {"content": "a" * 200}, case_id=self.case.pk), 201)
        Case.objects.filter(pk=self.case.pk).update(status=Case.Status.CLOSED)
        self.clear_notifications()
        self.assert_status(self.api(self.nurse, "post", "case-comments", {"content": "No"}, case_id=self.case.pk), 403)
        self.assert_status(self.api(self.nurse, "delete", "case-comments", case_id=self.case.pk), 405)
        response = self.assert_status(self.api(self.nurse, "get", "case-comments", case_id=self.case.pk), 200)
        self.assertEqual(len(response.data["comments"]), 1)
        self.assert_notifications()

    def test_comment_notification_failure_rolls_back_and_discards_callbacks(self):
        self.task(); self.task(current_assignee=self.next, assigned_department=self.c)
        calls = []
        def fail_second(**kwargs):
            calls.append(kwargs)
            if len(calls) == 2:
                raise RuntimeError("second notification failed")
            return handle_event(**kwargs)
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            with patch("collaboration.views.handle_event", side_effect=fail_second):
                with self.assertRaises(RuntimeError):
                    self.api(self.doctor, "post", "case-comments", {"content": "Rollback"}, case_id=self.case.pk)
        self.assertEqual(len(calls), 2)
        self.assertEqual(callbacks, [])
        self.assertFalse(Comment.objects.exists())
        self.assert_notifications()

    def test_notification_read_cannot_spoof_and_unknown_event_rejected(self):
        n = handle_event(event_type="task.assigned", recipient=self.nurse, task_id=7)
        self.assertFalse(n.is_read)
        with self.assertRaises(ValueError):
            handle_event(event_type="unknown", recipient=self.nurse)
        self.assert_status(self.api(self.nurse, "patch", "read_notification", {"recipient": self.next.pk,
            "message": "spoof", "is_read": False}, notification_id=n.pk), 200)
        n.refresh_from_db()
        self.assertEqual((n.recipient_id, n.message, n.is_read), (self.nurse.pk, "Task 7 was assigned to you.", True))
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(self.assert_status(self.api(self.next, "get", "notification_list"), 200).data["notifications"], [])

    def test_anonymous_pending_and_inactive_denied_across_modules(self):
        task = self.task()
        for user in (None, self.pending, self.rejected, self.inactive):
            for method, name, kwargs, data in (
                ("post", "task-start", {"task_id": task.pk}, {}),
                ("patch", "case-details", {"case_id": self.case.pk}, {"title": "No"}),
                ("post", "case-comments", {"case_id": self.case.pk}, {"content": "No"}),
                ("get", "notification_list", {}, {}), ("get", "analytics-summary", {}, {})):
                with self.subTest(user=getattr(user, "pk", None), endpoint=name):
                    response = self.api(user, method, name, data, **kwargs)
                    self.assertIn(response.status_code, (401, 403))
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.ASSIGNED)
        self.assertFalse(Comment.objects.exists())
        self.assert_notifications()

    def test_broadcast_callbacks_deferred_and_precise_groups_after_reassignment(self):
        task = self.task()
        with patch("analytics.broadcast.get_channel_layer") as analytics_layer, \
             patch("collaboration.services.notifications.get_channel_layer") as notification_layer:
            from unittest.mock import AsyncMock
            analytics_layer.return_value.group_send = AsyncMock()
            notification_layer.return_value.group_send = AsyncMock()
            with self.captureOnCommitCallbacks(execute=True):
                services.reassign_task(self.doctor, task.pk, {"current_assignee": self.next, "assigned_department": self.c})
                analytics_layer.return_value.group_send.assert_not_called()
                notification_layer.return_value.group_send.assert_not_called()
            self.assertCountEqual([c.args for c in analytics_layer.return_value.group_send.call_args_list],
                [(name, {"type": "analytics.updated"}) for name in ("analytics.hospital", f"analytics.department.{self.b.pk}", f"analytics.department.{self.c.pk}")])
            message = f"Task {task.pk} has been reassigned."
            self.assertCountEqual([c.args for c in notification_layer.return_value.group_send.call_args_list],
                [(f"user.{u.pk}", {"type": "notification.message", "message": message}) for u in (self.nurse, self.next)])

    def test_broadcast_deduplicates_departments_and_rollback_discards_callback(self):
        from unittest.mock import AsyncMock
        with patch("analytics.broadcast.get_channel_layer") as layer:
            layer.return_value.group_send = AsyncMock()
            with self.captureOnCommitCallbacks(execute=True):
                broadcast_analytics_update(self.a.pk, self.a.pk, None)
                with self.assertRaises(RuntimeError):
                    with transaction.atomic():
                        broadcast_analytics_update(self.c.pk)
                        raise RuntimeError("rollback")
            self.assertCountEqual([c.args[0] for c in layer.return_value.group_send.call_args_list],
                ["analytics.hospital", f"analytics.department.{self.a.pk}"])


@override_settings(CHANNEL_LAYERS=MEMORY_CHANNELS, PASSWORD_HASHERS=FAST_HASHERS,
                   ALLOWED_HOSTS=["testserver", "localhost"])
class FinalAnalyticsTests(Fixtures, APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.build()

    def summary(self, user, **filters):
        return self.assert_status(self.api(user, "get", "analytics-summary", filters), 200).data

    def test_empty_summary_zero_rates(self):
        data = self.summary(self.next)
        for metric in ("total_cases", "closed_cases", "active_tasks", "open_blockers", "closure_rate",
                       "average_waiting_hours", "blocked_tasks", "overdue_tasks", "blocked_or_overdue"):
            self.assertEqual(data[metric], 0, metric)

    def test_summary_mixed_data_scope_dates_waiting_time_and_no_double_count(self):
        now = timezone.now()
        closed = self.make_case(self.peer, self.a, status=Case.Status.CLOSED)
        self.make_case(self.next, self.c)
        blocked = self.task(status=Task.Status.BLOCKED, due_at=now-timedelta(days=1))
        Blocker.objects.create(task=blocked, reason="Synthetic", reported_by=self.nurse)
        late = self.task(status=Task.Status.IN_PROGRESS, due_at=now-timedelta(hours=1), started_at=now)
        Task.objects.filter(pk=late.pk).update(created_at=now-timedelta(hours=2))
        self.task(due_at=now+timedelta(days=1))
        self.task(case=closed, status=Task.Status.COMPLETED, due_at=now-timedelta(days=1))
        self.task(current_assignee=self.next, assigned_department=self.c)
        hospital = self.summary(self.admin)
        expected = {"total_cases": 3, "closed_cases": 1, "active_tasks": 4, "open_blockers": 1,
                    "closure_rate": 33.33, "average_waiting_hours": 2.0, "blocked_tasks": 1,
                    "overdue_tasks": 2, "blocked_or_overdue": 2}
        for metric, value in expected.items():
            self.assertEqual(hospital[metric], value, metric)
        nurse = self.summary(self.nurse)
        self.assertEqual((nurse["total_cases"], nurse["active_tasks"], nurse["open_blockers"]), (0, 3, 1))
        doctor = self.summary(self.doctor)
        self.assertEqual((doctor["total_cases"], doctor["active_tasks"], doctor["closure_rate"]), (2, 0, 50.0))
        self.assertEqual(self.summary(self.admin, department_id=self.c.pk)["active_tasks"], 1)
        # Shift one case and its task to a clearly different date.
        old = now - timedelta(days=30)
        Case.objects.filter(pk=closed.pk).update(created_at=old)
        Task.objects.filter(case=closed).update(created_at=old)
        today = timezone.localdate()
        filtered = self.summary(self.admin, start_date=str(today-timedelta(days=2)), end_date=str(today))
        self.assertEqual((filtered["total_cases"], filtered["closed_cases"], filtered["active_tasks"]), (2, 0, 4))
        historical = self.summary(self.admin, end_date=str(today-timedelta(days=10)))
        self.assertEqual((historical["total_cases"], historical["closed_cases"], historical["closure_rate"]), (1, 1, 100.0))

    def test_filter_permissions_invalid_dates_and_missing_department(self):
        for name in ("analytics-summary", "analytics-export"):
            self.assert_status(self.api(self.nurse, "get", name, {"department_id": self.a.pk}), 403)
            self.assert_status(self.api(self.admin, "get", name, {"department_id": 99999999}), 404)
            self.assert_status(self.api(self.admin, "get", name, {"start_date": "2026-02-02", "end_date": "2026-01-01"}), 400)
            self.assert_status(self.api(self.admin, "get", name, {"start_date": "not-a-date"}), 400)
            self.assert_status(self.api(self.admin, "get", name, {"department_id": 0}), 400)
        self.assert_status(self.api(self.nurse, "get", "analytics-staff"), 403)
        self.assert_status(self.api(self.nurse, "get", "analytics-departments"), 403)
        self.assert_status(self.api(self.nurse, "get", "analytics-department-detail", department_id=self.a.pk), 403)

    def test_csv_matches_json_summary_with_department_filter(self):
        self.task()
        filters = {"department_id": self.b.pk}
        summary = self.summary(self.admin, **filters)
        response = self.assert_status(self.api(self.admin, "get", "analytics-export", filters), 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("analytics-summary.csv", response["Content-Disposition"])
        rows = list(csv.reader(io.StringIO(response.content.decode())))
        self.assertEqual(rows[0], ["metric", "value"])
        self.assertEqual(dict(rows[1:]), {k: str(v) for k, v in summary.items()})

    def test_dashboard_overviews_and_distinct_blocked_cases(self):
        today = timezone.now()
        self.task(status=Task.Status.BLOCKED, due_at=today)
        self.task(status=Task.Status.BLOCKED, due_at=today)
        self.task(status=Task.Status.IN_PROGRESS, due_at=today)
        self.task(status=Task.Status.COMPLETED, completed_at=today)
        self.task(current_assignee=self.next, assigned_department=self.c)
        cases = self.assert_status(self.api(self.admin, "get", "analytic-cases-overview"), 200).data
        self.assertEqual(cases, {"cases_created_today": 1, "open_cases": 1, "blocked_cases": 1, "closed_cases": 0})
        tasks = self.assert_status(self.api(self.nurse, "get", "analytic-my-tasks-overview"), 200).data
        self.assertEqual(tasks, {"due_today": 3, "in_progress": 1, "blocked_tasks": 2, "completed_today": 1})
        dashboard = self.assert_status(self.api(self.admin, "get", "analytics-dashboard"), 200).data
        self.assertEqual((dashboard["active_cases"], dashboard["pending_tasks"], dashboard["completed_today"]), (1, 2, 1))
        self.assertGreaterEqual(dashboard["blocked_or_overdue"], 2)
        workloads = {r["department_id"]: r["active_tasks"] for r in dashboard["department_workload"]}
        self.assertEqual(workloads[self.b.pk], 3)
        self.assertEqual(workloads[self.c.pk], 1)

    def test_department_staff_summary_and_deactivated_department_scope(self):
        self.task()
        self.assertEqual(self.assert_status(self.api(self.admin, "get", "analytics-staff"), 200).data["active_approved_staff"], 8)
        depts = self.assert_status(self.api(self.admin, "get", "analytics-departments"), 200).data
        self.assertEqual((depts["total_departments"], depts["active_departments"], depts["unassigned_staff"]), (3, 3, 1))
        self.assertEqual(self.assert_status(self.api(self.nurse, "get", "analytics-department-detail", department_id=self.b.pk), 200).data["active_tasks"], 1)
        Department.objects.filter(pk=self.b.pk).update(is_active=False)
        self.assertEqual(self.summary(self.nurse)["active_tasks"], 0)
        self.assert_status(self.api(self.nurse, "get", "analytics-summary", {"department_id": self.b.pk}), 403)


@override_settings(CHANNEL_LAYERS=MEMORY_CHANNELS, PASSWORD_HASHERS=FAST_HASHERS,
                   ALLOWED_HOSTS=["testserver", "localhost"])
class FinalCommittedTests(Fixtures, TransactionTestCase):
    """Real commits; fixtures recreated per test, not hidden in TestCase savepoints."""
    def setUp(self):
        self.build()

    def test_committed_workflow_event_reaches_only_correct_sockets(self):
        async def scenario():
            sockets = []
            async def connect(consumer, user):
                ws = WebsocketCommunicator(consumer.as_asgi(), "/ws/test/")
                ws.scope["user"] = user
                sockets.append(ws)
                connected, _ = await ws.connect()
                self.assertTrue(connected)
                return ws
            try:
                hospital = await connect(AnalyticsConsumer, self.admin)
                dept_b = await connect(AnalyticsConsumer, self.nurse)
                dept_c = await connect(AnalyticsConsumer, self.next)
                dept_a = await connect(AnalyticsConsumer, self.doctor)
                old = await connect(NotificationConsumer, self.nurse)
                new = await connect(NotificationConsumer, self.next)
                other = await connect(NotificationConsumer, self.doctor)
                second_tab = await connect(NotificationConsumer, self.next)
                task = await database_sync_to_async(self.task)()
                await database_sync_to_async(services.reassign_task)(self.doctor, task.pk,
                    {"current_assignee": self.next, "assigned_department": self.c})
                for ws in (hospital, dept_b, dept_c):
                    self.assertEqual(await ws.receive_json_from(timeout=3), {"type": "analytics.updated"})
                message = {"type": "notification", "message": f"Task {task.pk} has been reassigned."}
                for ws in (old, new, second_tab):
                    self.assertEqual(await ws.receive_json_from(timeout=3), message)
                for ws in (dept_a, other, old, new, second_tab, hospital, dept_b, dept_c):
                    self.assertTrue(await ws.receive_nothing(timeout=0.1))
                await second_tab.disconnect(); sockets.remove(second_tab)
                # Reconnect and verify the next real event reaches both live tabs.
                reconnected = await connect(NotificationConsumer, self.next)
                await database_sync_to_async(services.cancel_task)(self.doctor, task.pk)
                cancel = {"type": "notification", "message": f"Task {task.pk} has been cancelled."}
                for ws in (new, reconnected):
                    self.assertEqual(await ws.receive_json_from(timeout=3), cancel)
                for ws in (hospital, dept_c):
                    self.assertEqual(await ws.receive_json_from(timeout=3), {"type": "analytics.updated"})
                for ws in (old, other, dept_b, dept_a):
                    self.assertTrue(await ws.receive_nothing(timeout=0.1))
            finally:
                for ws in reversed(sockets):
                    await ws.disconnect()
        async_to_sync(scenario)()
        self.assertEqual(Notification.objects.count(), 3)

    def test_socket_rejects_ineligible_users_and_analytics_without_department(self):
        async def scenario():
            for consumer in (AnalyticsConsumer, NotificationConsumer):
                for user in (AnonymousUser(), self.inactive, self.pending, self.rejected):
                    ws = WebsocketCommunicator(consumer.as_asgi(), "/ws/test/")
                    ws.scope["user"] = user
                    try:
                        connected, _ = await ws.connect()
                        self.assertFalse(connected)
                    finally:
                        await ws.disconnect()
            ws = WebsocketCommunicator(AnalyticsConsumer.as_asgi(), "/ws/analytics/")
            ws.scope["user"] = self.outsider
            try:
                connected, _ = await ws.connect()
                self.assertFalse(connected)
            finally:
                await ws.disconnect()
        async_to_sync(scenario)()

    def race(self, *operations):
        """Two independent PostgreSQL connections begin competing operations together."""
        barrier = Barrier(len(operations), timeout=10)
        def worker(operation):
            connections.close_all()
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SET lock_timeout = '8s'")
                    cursor.execute("SET statement_timeout = '12s'")
                barrier.wait()
                try:
                    operation()
                    return "success"
                except PermissionDenied:
                    return "denied"
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(operations)) as pool:
            futures = [pool.submit(worker, op) for op in operations]
            return [future.result(timeout=25) for future in futures]

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
    def test_concurrent_start_only_one_wins_and_one_notification(self):
        task = self.task()
        results = self.race(lambda: services.start_task(self.nurse, task.pk),
                            lambda: services.start_task(self.nurse, task.pk))
        self.assertCountEqual(results, ["success", "denied"])
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.IN_PROGRESS)
        self.assert_notifications((self.doctor, f"Task {task.pk} has been started."))

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
    def test_concurrent_complete_and_cancel_only_one_terminal_transition(self):
        task = self.task()
        results = self.race(lambda: services.complete_task(self.nurse, task.pk),
                            lambda: services.cancel_task(self.doctor, task.pk))
        self.assertCountEqual(results, ["success", "denied"])
        task.refresh_from_db()
        if task.status == Task.Status.COMPLETED:
            self.assertIsNotNone(task.completed_at); self.assertIsNone(task.cancelled_at)
            self.assert_notifications((self.doctor, f"Task {task.pk} has been completed."))
        else:
            self.assertEqual(task.status, Task.Status.CANCELLED)
            self.assertIsNotNone(task.cancelled_at); self.assertIsNone(task.completed_at)
            self.assert_notifications((self.nurse, f"Task {task.pk} has been cancelled."))

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
    def test_concurrent_close_and_create_task_never_leaves_open_task_in_closed_case(self):
        results = self.race(lambda: services.close_case(self.peer, self.case.pk),
                            lambda: services.create_task(self.doctor, self.task_data()))
        self.assertCountEqual(results, ["success", "denied"])
        self.case.refresh_from_db()
        if self.case.status == Case.Status.CLOSED:
            self.assertFalse(self.case.tasks.exists())
            self.assert_notifications((self.doctor, f"Case {self.case.pk} has been completed."))
        else:
            task = self.case.tasks.get()
            self.assertEqual(task.status, Task.Status.ASSIGNED)
            self.assert_notifications((self.nurse, f"Task {task.pk} was assigned to you."))

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
    def test_concurrent_resolve_same_blocker_only_one_notification(self):
        task = self.task(status=Task.Status.BLOCKED, previous_status=Task.Status.IN_PROGRESS)
        blocker = Blocker.objects.create(task=task, reason="Synthetic", reported_by=self.nurse)
        results = self.race(lambda: services.resolve_blocker(user=self.nurse, blocker_id=blocker.pk),
                            lambda: services.resolve_blocker(user=self.nurse, blocker_id=blocker.pk))
        self.assertCountEqual(results, ["success", "denied"])
        task.refresh_from_db(); blocker.refresh_from_db()
        self.assertEqual((task.status, task.previous_status, blocker.status), (Task.Status.IN_PROGRESS, None, Blocker.Status.RESOLVED))
        self.assert_notifications((self.doctor, f"Blocker {blocker.pk} has been resolved."))

    @skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
    def test_concurrent_report_two_blockers_preserves_previous_status(self):
        task = self.task(status=Task.Status.IN_PROGRESS)
        results = self.race(lambda: services.report_blocker(user=self.nurse, task_id=task.pk, reason="One"),
                            lambda: services.report_blocker(user=self.nurse, task_id=task.pk, reason="Two"))
        self.assertCountEqual(results, ["success", "success"])
        task.refresh_from_db()
        self.assertEqual((task.status, task.previous_status), (Task.Status.BLOCKED, Task.Status.IN_PROGRESS))
        blockers = list(task.blockers.all())
        self.assertEqual(len(blockers), 2)
        self.assert_notifications(*[(self.doctor, f"Blocker {b.pk} has been reported.") for b in blockers])
        self.clear_notifications()
        results = self.race(*[lambda b=b: services.resolve_blocker(user=self.nurse, blocker_id=b.pk) for b in blockers])
        self.assertCountEqual(results, ["success", "success"])
        task.refresh_from_db()
        self.assertEqual((task.status, task.previous_status), (Task.Status.IN_PROGRESS, None))
        self.assertFalse(task.blockers.filter(status=Blocker.Status.OPEN).exists())
        self.assert_notifications(*[(self.doctor, f"Blocker {b.pk} has been resolved.") for b in blockers])


@tag("redis")
@override_settings(PASSWORD_HASHERS=FAST_HASHERS, ALLOWED_HOSTS=["testserver", "localhost"])
class FinalRedisTests(Fixtures, TransactionTestCase):
    """Actual Redis, actual sessions, actual ASGI routes, actual database commits.

    A unique channel prefix prevents the test DB's user IDs from colliding
    with users connected to the normal development application.
    """
    def setUp(self):
        self.build()

    def test_authenticated_redis_workflow_delivery_and_origin_rejection(self):
        from config.asgi import application
        if CONFIGURED_CHANNELS["default"]["BACKEND"] != "channels_redis.core.RedisChannelLayer":
            self.skipTest("The configured channel layer is not Redis")
        layers = deepcopy(CONFIGURED_CHANNELS)
        layers["default"].setdefault("CONFIG", {})["prefix"] = "careflow-final-" + uuid4().hex

        def headers(user, origin=b"https://testserver"):
            client = Client()
            client.force_login(user)
            cookie = client.cookies[settings.SESSION_COOKIE_NAME].value
            return [(b"origin", origin), (b"cookie", f"{settings.SESSION_COOKIE_NAME}={cookie}".encode())]

        nurse_headers, doctor_headers = headers(self.nurse), headers(self.doctor)
        admin_headers, next_headers = headers(self.admin), headers(self.next)
        bad_origin = headers(self.nurse, b"https://untrusted.example.test")
        task = self.task()

        async def scenario():
            sockets = []
            async def connect(path, hdrs, expected=True):
                ws = WebsocketCommunicator(application, path, headers=hdrs)
                sockets.append(ws)
                self.assertEqual((await ws.connect(timeout=5))[0], expected)
                return ws
            try:
                doctor = await connect("/ws/notifications/", doctor_headers)
                nurse = await connect("/ws/notifications/", nurse_headers)
                hospital = await connect("/ws/analytics/", admin_headers)
                dept_b = await connect("/ws/analytics/", nurse_headers)
                other = await connect("/ws/analytics/", next_headers)
                await connect("/ws/notifications/", [(b"origin", b"https://testserver")], False)
                await connect("/ws/analytics/", bad_origin, False)
                await database_sync_to_async(services.start_task)(self.nurse, task.pk)
                self.assertEqual(await doctor.receive_json_from(timeout=5),
                    {"type": "notification", "message": f"Task {task.pk} has been started."})
                for ws in (hospital, dept_b):
                    self.assertEqual(await ws.receive_json_from(timeout=5), {"type": "analytics.updated"})
                for ws in (nurse, other):
                    self.assertTrue(await ws.receive_nothing(timeout=0.3))
            finally:
                for ws in reversed(sockets):
                    await ws.disconnect(timeout=5)
        with override_settings(CHANNEL_LAYERS=layers):
            async_to_sync(scenario)()
        task.refresh_from_db()
        self.assertEqual(task.status, Task.Status.IN_PROGRESS)
        self.assert_notifications((self.doctor, f"Task {task.pk} has been started."))
