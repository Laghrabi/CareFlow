from unittest.mock import AsyncMock, patch

from django.contrib.auth import get_user_model
from django.db import transaction
from django.urls import reverse
from rest_framework.test import APITestCase, APITransactionTestCase

from collaboration.models import Notification

from .models import Department, DepartmentMembership, Role


class DepartmentNotificationFixtures:
    def setUp(self):
        users = get_user_model().objects
        self.admin = users.create_superuser(
            email="admin@example.test", name="Hospital Admin", password="test-password"
        )
        self.department = Department.objects.create(name="Emergency")
        self.admin_role, _ = Role.objects.get_or_create(name="Administrator")
        self.nurse, _ = Role.objects.get_or_create(name="Nurse")
        self.staff = users.create_user(
            email="staff@example.test", name="Staff", approval_status="approved", is_active=True,
            requested_role=self.nurse,
        )
        self.previous = users.create_user(
            email="previous@example.test", name="Previous", approval_status="approved", is_active=True,
            requested_role=self.nurse,
        )
        self.membership = DepartmentMembership.objects.create(
            department=self.department, user=self.previous, role=self.admin_role
        )
        self.client.force_authenticate(user=self.admin)

    def create_department(self, **overrides):
        payload = {"name": "Neurology", "administrator": self.staff.pk}
        return self.client.post(
            reverse("department-list-create"), payload | overrides, format="json"
        )

    def add_member(self, **overrides):
        payload = {"department": self.department.pk, "user": self.staff.pk}
        return self.client.post(
            reverse("membership-list-create"), payload | overrides, format="json"
        )

    def remove_member(self, membership_id):
        return self.client.delete(reverse("membership-detail", args=[membership_id]))

    def transfer(self, recipient=None):
        return self.client.post(
            reverse("transfer-department-administrator", args=[self.department.pk]),
            {"new_administrator": (recipient or self.staff).pk},
            format="json",
        )

    def add_fixture_membership(self):
        return DepartmentMembership.objects.create(
            department=self.department, user=self.staff, role=self.nurse
        )


class DepartmentNotificationTests(DepartmentNotificationFixtures, APITestCase):
    def assert_notifications(self, *expected):
        self.assertCountEqual(
            Notification.objects.values_list("recipient_id", "message", "is_read"),
            [(recipient.pk, message, False) for recipient, message in expected],
        )

    def test_creation_notifies_appointed_administrator_only(self):
        response = self.create_department()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), {
            "id", "name", "description", "is_active", "accepts_new_tasks",
        })
        self.assert_notifications((
            self.staff, "You have been appointed administrator of the new department Neurology."
        ))

    def test_manage_staff_notifies_once_per_add_and_remove(self):
        added = self.add_member()
        self.assertEqual(added.status_code, 201)
        added_notification = (self.staff, "You have been added to Emergency as Nurse.")
        self.assert_notifications(added_notification)
        self.assertEqual(self.add_member().status_code, 400)
        self.assert_notifications(added_notification)
        removed = self.remove_member(added.data["id"])
        self.assertEqual(removed.status_code, 204)
        self.assert_notifications(
            added_notification, (self.staff, "You have been removed from Emergency.")
        )
        self.assertEqual(self.remove_member(added.data["id"]).status_code, 404)
        self.assertEqual(Notification.objects.count(), 2)

    def test_transfer_notifies_new_and_previous_administrators_only(self):
        for previous in (self.previous, self.admin):
            with self.subTest(previous_superuser=previous.is_superuser):
                with transaction.atomic():
                    self.membership.user = previous
                    self.membership.save(update_fields=["user"])
                    if previous.is_superuser:
                        self.add_fixture_membership()
                    response = self.transfer()
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.data, {
                        "message": "Department administration transferred successfully.",
                        "department_id": self.department.pk,
                        "previous_administrator_id": previous.pk,
                        "new_administrator_id": self.staff.pk,
                    })
                    self.assert_notifications(
                        (self.staff, "You are now the administrator of Emergency."),
                        (previous, "Your administrative responsibilities for Emergency have been transferred."),
                    )
                    memberships = DepartmentMembership.objects.filter(department=self.department)
                    self.assertTrue(memberships.filter(user=self.staff, role=self.admin_role).exists())
                    if previous.is_superuser:
                        self.assertFalse(memberships.filter(user=previous).exists())
                    else:
                        self.assertTrue(memberships.filter(user=previous, role=self.nurse).exists())
                    transaction.set_rollback(True)

    def test_unauthorized_and_invalid_operations_do_not_notify(self):
        membership = self.add_fixture_membership()
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.create_department().status_code, 403)
        self.assertEqual(self.add_member().status_code, 403)
        self.assertEqual(self.remove_member(membership.pk).status_code, 403)
        self.assertEqual(self.transfer().status_code, 403)
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.create_department(name="Emergency").status_code, 400)
        self.assertEqual(self.add_member(role=self.admin_role.pk).status_code, 400)
        self.assertEqual(self.remove_member(self.membership.pk).status_code, 409)
        self.assertEqual(self.transfer(self.previous).status_code, 400)
        self.assert_notifications()

    def test_persistence_failure_rolls_back_creation_addition_and_removal(self):
        for operation in (self.create_department, self.add_member):
            with self.subTest(operation=operation.__name__):
                self.assert_event_write_fails(operation)
        self.assertFalse(Department.objects.filter(name="Neurology").exists())
        self.assertFalse(DepartmentMembership.objects.filter(user=self.staff).exists())

        membership = self.add_fixture_membership()
        self.assert_event_write_fails(lambda: self.remove_member(membership.pk))
        self.assertTrue(DepartmentMembership.objects.filter(pk=membership.pk).exists())

    def assert_event_write_fails(self, operation):
        with patch.object(Notification.objects, "create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                operation()
        self.assert_notifications()

    def test_second_notification_failure_rolls_back_entire_transfer(self):
        original_create = Notification.objects.create
        original_timestamp = self.department.updated_at

        def fail_for_previous_administrator(**kwargs):
            if kwargs["recipient"] == self.previous:
                raise RuntimeError("second notification failed")
            return original_create(**kwargs)

        with patch.object(Notification.objects, "create", side_effect=fail_for_previous_administrator):
            with self.captureOnCommitCallbacks() as callbacks:
                with self.assertRaisesMessage(RuntimeError, "second notification failed"):
                    self.transfer()
        self.membership.refresh_from_db()
        self.department.refresh_from_db()
        self.assertEqual(self.membership.role, self.admin_role)
        self.assertEqual(self.department.updated_at, original_timestamp)
        self.assertFalse(DepartmentMembership.objects.filter(user=self.staff).exists())
        self.assert_notifications()
        self.assertEqual(callbacks, [])


class DepartmentNotificationCommitTests(DepartmentNotificationFixtures, APITransactionTestCase):
    @patch("collaboration.services.notifications.get_channel_layer")
    def test_broadcast_targets_private_group_only_after_commit(self, get_layer):
        send = get_layer.return_value.group_send = AsyncMock()
        with transaction.atomic():
            self.assertEqual(self.add_member().status_code, 201)
            self.assertEqual(Notification.objects.count(), 1)
            send.assert_not_awaited()
        send.assert_awaited_once_with(
            f"user.{self.staff.pk}",
            {"type": "notification.message", "message": "You have been added to Emergency as Nurse."},
        )

    @patch("collaboration.services.notifications.get_channel_layer")
    def test_outer_rollback_discards_notification_and_broadcast(self, get_layer):
        with transaction.atomic():
            self.assertEqual(self.add_member().status_code, 201)
            self.assertEqual(Notification.objects.count(), 1)
            transaction.set_rollback(True)
        get_layer.assert_not_called()
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(DepartmentMembership.objects.filter(user=self.staff).exists())

    @patch("collaboration.services.notifications.get_channel_layer")
    def test_broadcast_failure_keeps_committed_membership_and_notification(self, get_layer):
        send = get_layer.return_value.group_send = AsyncMock(side_effect=RuntimeError("WebSocket unavailable"))
        with self.assertLogs("django.db.backends.base", level="ERROR"):
            self.assertEqual(self.add_member().status_code, 201)
        send.assert_awaited_once()
        self.assertEqual(Notification.objects.get().recipient, self.staff)
        self.assertTrue(DepartmentMembership.objects.filter(user=self.staff).exists())
