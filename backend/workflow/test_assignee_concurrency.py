"""Regression tests for stale assignees and PostgreSQL row locking.

Place in backend/workflow/test_assignee_concurrency.py.
Uses the existing final suite's fixtures and a separate test database.
Deletion uses the ORM, not the new accounts Delete User endpoint.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection, connections, transaction
from django.db.models import ProtectedError
from django.test import TransactionTestCase, override_settings

from collaboration.models import Notification
from organizations.models import DepartmentMembership
from workflow import services
from workflow.models import Case, Task
from workflow.test_careflow_final import Fixtures, FAST_HASHERS, MEMORY_CHANNELS


@override_settings(CHANNEL_LAYERS=MEMORY_CHANNELS,
                   PASSWORD_HASHERS=FAST_HASHERS,
                   ALLOWED_HOSTS=['testserver', 'localhost'])
class AssigneeConcurrencyTests(Fixtures, TransactionTestCase):
    def setUp(self):
        self.build()

    @staticmethod
    def _worker(operation):
        connections.close_all()
        try:
            if connection.vendor == 'postgresql':
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                    cursor.execute("SET statement_timeout = '10s'")
            return operation()
        finally:
            connections.close_all()

    def _mutate_on_other_connection(self, operation):
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(self._worker, operation).result(timeout=15)

    def _delete_user(self, user_id):
        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=user_id)
            user.delete()

    def _post_after_validation(self, view_service, actor, route, payload,
                               mutation, **kwargs):
        # The view has already validated the serializer at this point.
        # Commit a concurrent account change on a separate connection before
        # allowing the real service to run with the stale validated object.
        original = getattr(services, view_service)
        def interleave(*args, **kw):
            self._mutate_on_other_connection(mutation)
            return original(*args, **kw)
        with patch('workflow.views.' + view_service, side_effect=interleave) as hook:
            response = self.api(actor, 'post', route, payload, **kwargs)
        hook.assert_called_once()
        return response

    def _task_payload(self, target):
        return dict(case=self.case.pk, title='Race task',
                    current_assignee=target.pk, assigned_department=self.b.pk)

    def _assert_missing(self, response):
        self.assert_status(response, 400)
        self.assertIn('current_assignee', response.data)
        self.assertFalse(Notification.objects.exists())

    def test_create_task_target_deleted_after_validation(self):
        target = self.backup.pk
        response = self._post_after_validation(
            'create_task', self.doctor, 'task-list-create',
            self._task_payload(self.backup), lambda: self._delete_user(target))
        self._assert_missing(response)
        self.assertFalse(Task.objects.exists())
        self.assertFalse(get_user_model().objects.filter(pk=target).exists())

    def test_first_task_target_deleted_rolls_back_case(self):
        target = self.backup.pk
        case_count = Case.objects.count()
        data = self.case_data()
        data['lead_department'] = self.a.pk
        data['date_of_birth'] = '1994-01-01'
        data['first_task'].update(current_assignee=target, assigned_department=self.b.pk)
        response = self._post_after_validation(
            'create_case', self.doctor, 'case-list-create', data,
            lambda: self._delete_user(target))
        self._assert_missing(response)
        self.assertEqual(Case.objects.count(), case_count)
        self.assertFalse(Task.objects.exists())

    def test_normal_reassignment_target_deleted_after_validation(self):
        task = self.task()
        target = self.backup.pk
        response = self._post_after_validation(
            'reassign_task', self.doctor, 'task-reassign',
            {'current_assignee': target}, lambda: self._delete_user(target),
            task_id=task.pk)
        self._assert_missing(response)
        task.refresh_from_db()
        self.assertEqual(task.current_assignee_id, self.nurse.pk)
        self.assertEqual(task.assigned_department_id, self.b.pk)

    def test_exceptional_reassignment_target_deleted_after_validation(self):
        task = self.task(current_assignee=self.inactive)
        target = self.backup.pk
        response = self._post_after_validation(
            'exceptionally_reassign_task', self.admin, 'task-exceptional-reassign',
            {'current_assignee': target, 'reason': 'Recovery'},
            lambda: self._delete_user(target), task_id=task.pk)
        self._assert_missing(response)
        task.refresh_from_db()
        self.assertEqual(task.current_assignee_id, self.inactive.pk)
        self.assertEqual(task.assigned_department_id, self.b.pk)

    def test_create_task_target_deactivated_after_validation(self):
        target = self.backup.pk
        response = self._post_after_validation(
            'create_task', self.doctor, 'task-list-create',
            self._task_payload(self.backup),
            lambda: get_user_model().objects.filter(pk=target).update(is_active=False))
        self.assert_status(response, 403)
        self.assertFalse(Task.objects.exists())
        self.assertFalse(Notification.objects.exists())

    def test_reassignment_target_no_longer_approved(self):
        task = self.task()
        target = self.backup.pk
        response = self._post_after_validation(
            'reassign_task', self.doctor, 'task-reassign', {'current_assignee': target},
            lambda: get_user_model().objects.filter(pk=target).update(approval_status='pending'),
            task_id=task.pk)
        self.assert_status(response, 403)
        task.refresh_from_db()
        self.assertEqual(task.current_assignee_id, self.nurse.pk)
        self.assertFalse(Notification.objects.exists())

    def test_create_task_target_membership_removed_after_validation(self):
        response = self._post_after_validation(
            'create_task', self.doctor, 'task-list-create', self._task_payload(self.backup),
            lambda: DepartmentMembership.objects.filter(user_id=self.backup.pk,
                                                       department_id=self.b.pk).delete())
        self.assert_status(response, 403)
        self.assertFalse(Task.objects.exists())
        self.assertFalse(Notification.objects.exists())

    @skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks')
    def test_create_task_holds_assignee_row_lock_until_commit(self):
        target = self.backup.pk
        real_permission = services.can_create_task
        def assert_locked(*args, **kwargs):
            def competing_delete_lock():
                with transaction.atomic():
                    get_user_model().objects.select_for_update(nowait=True).get(pk=target)
            with self.assertRaises(DatabaseError) as caught:
                self._mutate_on_other_connection(competing_delete_lock)
            cause = caught.exception.__cause__
            code = getattr(cause, 'sqlstate', None) or getattr(cause, 'pgcode', None)
            self.assertEqual(code, '55P03')  # lock_not_available, not arbitrary DB error
            return real_permission(*args, **kwargs)
        with patch('workflow.services.can_create_task', side_effect=assert_locked):
            task = services.create_task(self.doctor, self.task_data(current_assignee=self.backup))
        self.assertEqual(task.current_assignee_id, target)
        self.assert_notifications((self.backup, f'Task {task.pk} was assigned to you.'))
        # After the task commits, deletion is denied by the existing PROTECT FK.
        with self.assertRaises(ProtectedError):
            self._mutate_on_other_connection(lambda: self._delete_user(target))
        self.assertTrue(get_user_model().objects.filter(pk=target).exists())

    @skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks')
    def test_delete_lock_first_create_waits_and_returns_validation_error(self):
        target = self.backup.pk
        locked = Event()
        release = Event()
        entering_service = Event()
        original = services._lock_assignee
        def delete_first():
            with transaction.atomic():
                user = get_user_model().objects.select_for_update().get(pk=target)
                locked.set()
                if not release.wait(8):
                    raise AssertionError('Timed out waiting to finish deletion')
                user.delete()
        def mark_lock_attempt(assignee):
            entering_service.set()
            return original(assignee)
        with ThreadPoolExecutor(max_workers=2) as pool:
            deleting = pool.submit(self._worker, delete_first)
            try:
                self.assertTrue(locked.wait(5))
                with patch('workflow.services._lock_assignee', side_effect=mark_lock_attempt):
                    creating = pool.submit(self._worker, lambda: self.api(
                        self.doctor, 'post', 'task-list-create', self._task_payload(self.backup)))
                    try:
                        self.assertTrue(entering_service.wait(5))
                        # The deletion owns the row; creation cannot complete yet.
                        self.assertFalse(creating.done())
                    finally:
                        release.set()
                    deleting.result(timeout=15)
                    response = creating.result(timeout=15)
            finally:
                release.set()
        self._assert_missing(response)
        self.assertFalse(Task.objects.exists())
