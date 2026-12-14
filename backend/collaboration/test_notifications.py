"""Notification API, persistence, event, and broadcast-boundary regression tests.

No Workflow data is required. Live WebSocket/Redis delivery belongs to the
separate WebSockets test phase.
"""

from unittest.mock import call, patch

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.test import APITestCase

from collaboration.models import Notification
from collaboration.services.events import handle_event
from collaboration.services.notifications import create_notification


class NotificationAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        for name, state, active in (
            ("alice", "approved", True),
            ("bob", "approved", True),
            ("pending", "pending", True),
            ("rejected", "rejected", True),
            ("inactive", "approved", False),
        ):
            setattr(
                cls,
                name,
                User.objects.create_user(
                    email=f"notify.{name}@example.test",
                    name=f"Notify {name.title()}",
                    password="test-password-123!",
                    approval_status=state,
                    is_active=active,
                ),
            )

        cls.list_url = reverse("notification_list")

    def setUp(self):
        self.client.force_authenticate(user=self.alice)

    def read_url(self, notification):
        return reverse("read_notification", kwargs={"notification_id": notification.pk})

    def make_notification(self, recipient=None, message="A new task"):
        return Notification.objects.create(
            recipient=recipient or self.alice,
            message=message,
        )

    def test_empty_list(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {"notifications": []})

    def test_many_notifications_are_isolated_by_recipient(self):
        own = [self.make_notification(message=f"Alice #{i}") for i in range(25)]
        others = [self.make_notification(self.bob, f"Bob #{i}") for i in range(10)]

        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        items = response.data["notifications"]
        self.assertEqual(len(items), 25)
        self.assertEqual({item["id"] for item in items}, {n.pk for n in own})
        self.assertTrue(all(item["recipient"] == self.alice.pk for item in items))
        self.assertTrue({n.pk for n in others}.isdisjoint({item["id"] for item in items}))

    def test_list_serializes_all_documented_fields(self):
        notification = self.make_notification(message="Handoff ready")
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        item = response.data["notifications"][0]
        self.assertEqual(set(item), {"id", "recipient", "message", "is_read", "created_at"})
        self.assertEqual(item["id"], notification.pk)
        self.assertEqual(item["recipient"], self.alice.pk)
        self.assertEqual(item["message"], "Handoff ready")
        self.assertIs(item["is_read"], False)
        self.assertIsNotNone(parse_datetime(item["created_at"]))

    def test_list_preserves_mixed_read_states(self):
        unread = self.make_notification(message="Unread")
        read = self.make_notification(message="Read")
        read.is_read = True
        read.save(update_fields=["is_read"])
        response = self.client.get(self.list_url)
        states = {item["id"]: item["is_read"] for item in response.data["notifications"]}
        self.assertEqual(states, {unread.pk: False, read.pk: True})

    def test_patch_marks_own_notification_as_read(self):
        notification = self.make_notification()
        response = self.client.patch(self.read_url(notification), {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)
        self.assertEqual(response.data["id"], notification.pk)
        self.assertIs(response.data["is_read"], True)

    def test_repeating_patch_is_idempotent(self):
        notification = self.make_notification()
        for _ in range(3):
            response = self.client.patch(self.read_url(notification), {}, format="json")
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertIs(response.data["is_read"], True)
        self.assertEqual(Notification.objects.count(), 1)

    def test_patch_only_changes_target_notification(self):
        target = self.make_notification(message="Target")
        untouched = self.make_notification(message="Untouched")
        self.client.patch(self.read_url(target), {}, format="json")
        target.refresh_from_db()
        untouched.refresh_from_db()
        self.assertTrue(target.is_read)
        self.assertFalse(untouched.is_read)

    def test_cannot_patch_another_users_notification(self):
        foreign = self.make_notification(self.bob, "Private Bob message")
        response = self.client.patch(self.read_url(foreign), {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        foreign.refresh_from_db()
        self.assertFalse(foreign.is_read)
        self.assertEqual(foreign.message, "Private Bob message")

    def test_nonexistent_notification_returns_404(self):
        existing = self.make_notification()
        missing_id = existing.pk + 1000000
        self.assertFalse(Notification.objects.filter(pk=missing_id).exists())
        url = reverse("read_notification", kwargs={"notification_id": missing_id})
        response = self.client.patch(url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        existing.refresh_from_db()
        self.assertFalse(existing.is_read)

    def test_patch_payload_cannot_spoof_recipient_or_message(self):
        notification = self.make_notification(message="Original message")
        response = self.client.patch(
            self.read_url(notification),
            {"recipient": self.bob.pk, "message": "Fake", "is_read": False,
             "id": 999999, "created_at": "2000-01-01T00:00:00Z"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        notification.refresh_from_db()
        self.assertEqual(notification.pk, response.data["id"])
        self.assertEqual(notification.recipient_id, self.alice.pk)
        self.assertEqual(notification.message, "Original message")
        self.assertTrue(notification.is_read)
        self.assertNotEqual(notification.created_at.year, 2000)

    def test_anonymous_user_cannot_list_or_mark_read(self):
        notification = self.make_notification()
        self.client.force_authenticate(user=None)
        self.assertIn(self.client.get(self.list_url).status_code, (401, 403))
        self.assertIn(self.client.patch(self.read_url(notification)).status_code, (401, 403))
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)

    def test_pending_rejected_and_inactive_users_are_denied(self):
        notification = self.make_notification()
        for user in (self.pending, self.rejected, self.inactive):
            with self.subTest(user=user.email):
                self.client.force_authenticate(user=user)
                self.assertEqual(self.client.get(self.list_url).status_code, 403)
                self.assertEqual(self.client.patch(self.read_url(notification)).status_code, 403)
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)

    def test_unsupported_methods_return_405(self):
        notification = self.make_notification()
        read_url = self.read_url(notification)
        for method in ("post", "put", "delete"):
            with self.subTest(endpoint="list", method=method):
                response = getattr(self.client, method)(self.list_url)
                self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        for method in ("get", "post", "put", "delete"):
            with self.subTest(endpoint="read", method=method):
                response = getattr(self.client, method)(read_url)
                self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        notification.refresh_from_db()
        self.assertFalse(notification.is_read)

    def test_deleting_recipient_cascades_to_notifications(self):
        own = self.make_notification(message="Keep")
        foreign = self.make_notification(self.bob, "Delete with Bob")
        self.bob.delete()
        self.assertTrue(Notification.objects.filter(pk=own.pk).exists())
        self.assertFalse(Notification.objects.filter(pk=foreign.pk).exists())


class NotificationServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.alice = User.objects.create_user(
            email="service.alice@example.test", name="Service Alice",
            password="test-password-123!", is_active=True, approval_status="approved",
        )
        cls.bob = User.objects.create_user(
            email="service.bob@example.test", name="Service Bob",
            password="test-password-123!", is_active=True, approval_status="approved",
        )

    def test_service_persists_recipient_message_and_unread_state(self):
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            notification = create_notification(recipient=self.alice, message="Task assigned")
        self.assertEqual(notification.recipient_id, self.alice.pk)
        self.assertEqual(notification.message, "Task assigned")
        self.assertFalse(notification.is_read)
        self.assertIsNotNone(notification.created_at)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(len(callbacks), 1)

    def test_service_broadcast_is_deferred_until_commit_callback(self):
        with patch("collaboration.services.notifications.get_channel_layer") as layer:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                create_notification(recipient=self.alice, message="Deferred")
                layer.assert_not_called()
            self.assertEqual(len(callbacks), 1)
            layer.assert_not_called()

    def test_commit_callback_targets_correct_private_group(self):
        with patch("collaboration.services.notifications.get_channel_layer") as layer, \
             patch("collaboration.services.notifications.async_to_sync") as adapter:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                notification = create_notification(recipient=self.alice, message="Private alert")
            self.assertEqual(len(callbacks), 1)
            layer.assert_called_once_with()
            adapter.assert_called_once_with(layer.return_value.group_send)
            adapter.return_value.assert_called_once_with(
                f"user.{self.alice.pk}",
                {"type": "notification.message", "message": notification.message},
            )

    def test_two_recipients_use_separate_broadcast_groups(self):
        with patch("collaboration.services.notifications.get_channel_layer"), \
             patch("collaboration.services.notifications.async_to_sync") as adapter:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                create_notification(recipient=self.alice, message="For Alice")
                create_notification(recipient=self.bob, message="For Bob")
            self.assertEqual(len(callbacks), 2)
            self.assertEqual(
                adapter.return_value.call_args_list,
                [
                    call(f"user.{self.alice.pk}",
                         {"type": "notification.message", "message": "For Alice"}),
                    call(f"user.{self.bob.pk}",
                         {"type": "notification.message", "message": "For Bob"}),
                ],
            )

    def test_database_rollback_cancels_record_and_broadcast(self):
        with patch("collaboration.services.notifications.get_channel_layer") as layer:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                with self.assertRaisesRegex(RuntimeError, "simulated failure"):
                    with transaction.atomic():
                        create_notification(recipient=self.alice, message="Rolled back")
                        raise RuntimeError("simulated failure")
            self.assertEqual(len(callbacks), 0)
            layer.assert_not_called()
        self.assertFalse(Notification.objects.filter(message="Rolled back").exists())

    def test_supported_events_create_expected_messages_without_workflow(self):

        cases = (
            ("task.created", {"task_id": 1},
             "Task 1 has been created."),

            ("task.assigned", {"task_id": 2},
             "Task 2 was assigned to you."),

            ("task.started", {"task_id": 3},
             "Task 3 has been started."),

            ("task.completed", {"task_id": 4},
             "Task 4 has been completed."),

            ("task.reassigned", {"task_id": 5},
             "Task 5 has been reassigned."),

            ("blocker.reported", {"blocker_id": 6},
             "Blocker 6 has been reported."),

            ("blocker.assigned", {"blocker_id": 7},
             "Blocker 7 was assigned to you."),

            ("blocker.resolved", {"blocker_id": 8},
             "Blocker 8 has been resolved."),

            ("comment.created", {"case_id": 9},
             "A new comment was added to case 9."),

            ("case.completed", {"case_id": 10},
             "Case 10 has been completed."),
        )

        for event_type, kwargs, expected in cases:
            with self.subTest(event_type=event_type):
                notification = handle_event(
                    event_type=event_type,
                    recipient=self.alice,
                    **kwargs
                )

                self.assertEqual(notification.message, expected)
                self.assertEqual(
                    notification.recipient_id, self.alice.pk
                )
                self.assertFalse(notification.is_read)

        self.assertEqual(Notification.objects.count(), 10)

    def test_unknown_event_rejected_without_creating_notification(self):
        with self.assertRaises(ValueError):
            handle_event(event_type="invalid.event", recipient=self.alice, task_id=1)
        self.assertEqual(Notification.objects.count(), 0)
