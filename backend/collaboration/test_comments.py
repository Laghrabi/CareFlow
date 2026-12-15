from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from collaboration.models import Comment, Notification
from collaboration.services.events import handle_event
from organizations.models import Department
from workflow.models import Case, Task


class CommentAPITests(APITestCase):
    """
    Advanced Comments API tests:
    - Read and create behavior
    - Authentication and authorization
    - Validation
    - Case isolation
    - Field spoofing
    - Data integrity
    - Notification recipients, commit callbacks, and rollback
    """

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        # Approved doctor
        cls.doctor = User.objects.create_user(
            email="comments.doctor@example.test",
            name="Comments Doctor",
            password="test-password-123!",
            is_active=True,
            approval_status="approved",
        )

        # Another approved doctor
        cls.other_doctor = User.objects.create_user(
            email="comments.other@example.test",
            name="Other Doctor",
            password="test-password-123!",
            is_active=True,
            approval_status="approved",
        )

        # Users who must NOT access comments
        cls.pending_user = User.objects.create_user(
            email="comments.pending@example.test",
            name="Pending User",
            password="test-password-123!",
            is_active=True,
            approval_status="pending",
        )

        cls.rejected_user = User.objects.create_user(
            email="comments.rejected@example.test",
            name="Rejected User",
            password="test-password-123!",
            is_active=True,
            approval_status="rejected",
        )

        cls.inactive_user = User.objects.create_user(
            email="comments.inactive@example.test",
            name="Inactive User",
            password="test-password-123!",
            is_active=False,
            approval_status="approved",
        )

        # Two independent departments
        cls.emergency = Department.objects.create(
            name="Comments Emergency"
        )

        cls.radiology = Department.objects.create(
            name="Comments Radiology"
        )

        # Two independent cases
        cls.case = Case.objects.create(
            title="Comments test case A",
            patient_full_name="Test Patient A",
            date_of_birth=date(1990, 1, 1),
            cni="TEST-COMMENT-A",
            gender=Case.Gender.FEMALE,
            lead_department=cls.emergency,
            created_by=cls.doctor,
        )

        cls.other_case = Case.objects.create(
            title="Comments test case B",
            patient_full_name="Test Patient B",
            date_of_birth=date(1992, 2, 2),
            cni="TEST-COMMENT-B",
            gender=Case.Gender.MALE,
            lead_department=cls.radiology,
            created_by=cls.other_doctor,
        )

        cls.url = reverse(
            "case-comments",
            kwargs={"case_id": cls.case.pk}
        )

        cls.other_url = reverse(
            "case-comments",
            kwargs={"case_id": cls.other_case.pk}
        )

    def setUp(self):
        self.client.force_authenticate(user=self.doctor)

    # --------------------------------------------------
    # TEST 1: Complete comment creation
    # --------------------------------------------------

    def test_create_saves_author_case_content_and_timestamp(self):
        response = self.client.post(
            self.url,
            {"content": "Patient is ready"},
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(Comment.objects.count(), 1)

        comment = Comment.objects.get(
            pk=response.data["id"]
        )

        self.assertEqual(comment.author_id, self.doctor.pk)
        self.assertEqual(comment.case_id, self.case.pk)
        self.assertEqual(comment.content, "Patient is ready")
        self.assertIsNotNone(comment.created_at)

        self.assertEqual(
            response.data["author"],
            self.doctor.pk
        )

        self.assertEqual(
            response.data["case"],
            self.case.pk
        )

    # --------------------------------------------------
    # TEST 2: Empty comment list
    # --------------------------------------------------

    def test_get_returns_empty_list_when_no_comments_exist(self):
        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(
            response.data,
            {"comments": []}
        )

    # --------------------------------------------------
    # TEST 3: Heavy case isolation test
    # --------------------------------------------------

    def test_get_isolates_cases_even_with_many_comments(self):
        inside = [
            Comment.objects.create(
                case=self.case,
                author=self.doctor,
                content=f"Inside {number}",
            )
            for number in range(25)
        ]

        for number in range(5):
            Comment.objects.create(
                case=self.other_case,
                author=self.other_doctor,
                content=f"Outside {number}",
            )

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        returned = response.data["comments"]

        self.assertEqual(len(returned), 25)

        self.assertEqual(
            {item["id"] for item in returned},
            {comment.pk for comment in inside},
        )

        self.assertTrue(
            all(
                item["case"] == self.case.pk
                for item in returned
            )
        )

    # --------------------------------------------------
    # TEST 4: Other case URL returns correct data
    # --------------------------------------------------

    def test_other_case_url_returns_only_its_own_comments(self):
        Comment.objects.create(
            case=self.case,
            author=self.doctor,
            content="Emergency note"
        )

        other = Comment.objects.create(
            case=self.other_case,
            author=self.other_doctor,
            content="Radiology note"
        )

        response = self.client.get(self.other_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(
            len(response.data["comments"]),
            1
        )

        self.assertEqual(
            response.data["comments"][0]["id"],
            other.pk
        )

    # --------------------------------------------------
    # TEST 5: Invalid content variations
    # --------------------------------------------------

    def test_rejects_missing_empty_blank_and_null_content(self):
        invalid_payloads = (
            {},
            {"content": ""},
            {"content": "  \n\t   "},
            {"content": None},
        )

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post(
                    self.url,
                    payload,
                    format="json"
                )

                self.assertEqual(
                    response.status_code,
                    status.HTTP_400_BAD_REQUEST
                )

                self.assertEqual(
                    Comment.objects.count(),
                    0
                )

    # --------------------------------------------------
    # TEST 6: Exact length boundary
    # --------------------------------------------------

    def test_exactly_200_characters_allowed_but_201_rejected(self):
        good_response = self.client.post(
            self.url,
            {"content": "A" * 200},
            format="json"
        )

        self.assertEqual(
            good_response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(
            len(Comment.objects.get().content),
            200
        )

        bad_response = self.client.post(
            self.url,
            {"content": "A" * 201},
            format="json"
        )

        self.assertEqual(
            bad_response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

        self.assertEqual(
            Comment.objects.count(),
            1
        )

    # --------------------------------------------------
    # TEST 7: Whitespace trimming
    # --------------------------------------------------

    def test_comment_whitespace_is_trimmed_before_saving(self):
        response = self.client.post(
            self.url,
            {"content": "  Ready for transfer  "},
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(
            Comment.objects.get().content,
            "Ready for transfer"
        )

    # --------------------------------------------------
    # TEST 8: Protection against field spoofing
    # --------------------------------------------------

    def test_client_cannot_spoof_author_case_or_read_only_fields(self):
        response = self.client.post(
            self.url,
            {
                "content": "Protected fields",
                "author": self.other_doctor.pk,
                "case": self.other_case.pk,
                "id": 987654,
                "created_at": "2000-01-01T00:00:00Z",
            },
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        saved = Comment.objects.get(
            pk=response.data["id"]
        )

        self.assertEqual(
            saved.author_id,
            self.doctor.pk
        )

        self.assertEqual(
            saved.case_id,
            self.case.pk
        )

        self.assertNotEqual(saved.pk, 987654)
        self.assertNotEqual(saved.created_at.year, 2000)

    # --------------------------------------------------
    # TEST 9: Closed case behavior
    # --------------------------------------------------

    def test_closed_case_can_be_read_but_cannot_receive_comments(self):
        existing = Comment.objects.create(
            case=self.case,
            author=self.doctor,
            content="Existing history"
        )

        self.case.status = Case.Status.CLOSED
        self.case.save(update_fields=["status"])

        read = self.client.get(self.url)

        write = self.client.post(
            self.url,
            {"content": "Late update"},
            format="json"
        )

        self.assertEqual(
            read.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(
            read.data["comments"][0]["id"],
            existing.pk
        )

        self.assertEqual(
            write.status_code,
            status.HTTP_403_FORBIDDEN
        )

        self.assertEqual(Comment.objects.count(), 1)

    # --------------------------------------------------
    # TEST 10: Nonexistent case
    # --------------------------------------------------

    def test_missing_case_returns_404_for_get_and_post(self):
        missing_id = max(
            self.case.pk,
            self.other_case.pk
        ) + 100000

        self.assertFalse(
            Case.objects.filter(pk=missing_id).exists()
        )

        url = reverse(
            "case-comments",
            kwargs={"case_id": missing_id}
        )

        self.assertEqual(
            self.client.get(url).status_code,
            status.HTTP_404_NOT_FOUND
        )

        self.assertEqual(
            self.client.post(
                url,
                {"content": "Test"},
                format="json"
            ).status_code,
            status.HTTP_404_NOT_FOUND
        )

        self.assertEqual(Comment.objects.count(), 0)

    # --------------------------------------------------
    # TEST 11: Anonymous user
    # --------------------------------------------------

    def test_anonymous_user_cannot_read_or_write(self):
        self.client.force_authenticate(user=None)

        read = self.client.get(self.url)

        write = self.client.post(
            self.url,
            {"content": "Unauthorized"},
            format="json"
        )

        self.assertIn(read.status_code, (401, 403))
        self.assertIn(write.status_code, (401, 403))

        self.assertEqual(Comment.objects.count(), 0)

    # --------------------------------------------------
    # TEST 12: All forbidden account states
    # --------------------------------------------------

    def test_pending_rejected_and_inactive_users_cannot_read_or_write(self):
        users = (
            self.pending_user,
            self.rejected_user,
            self.inactive_user,
        )

        for user in users:
            with self.subTest(user=user.email):
                self.client.force_authenticate(user=user)

                read = self.client.get(self.url)

                write = self.client.post(
                    self.url,
                    {"content": "Not allowed"},
                    format="json"
                )

                self.assertEqual(
                    read.status_code,
                    status.HTTP_403_FORBIDDEN
                )

                self.assertEqual(
                    write.status_code,
                    status.HTTP_403_FORBIDDEN
                )

                self.assertEqual(
                    Comment.objects.count(),
                    0
                )

    # --------------------------------------------------
    # TEST 13: Approved user can read shared case
    # --------------------------------------------------

    def test_another_approved_user_can_read_comments(self):
        comment = Comment.objects.create(
            case=self.case,
            author=self.doctor,
            content="Shared case note"
        )

        self.client.force_authenticate(
            user=self.other_doctor
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(
            response.data["comments"][0]["id"],
            comment.pk
        )

    # --------------------------------------------------
    # TEST 14: Approved user can comment on open case
    # --------------------------------------------------

    def test_other_approved_user_can_comment_on_open_case(self):
        # Matches the team's current can_create_comment() rule.
        self.client.force_authenticate(
            user=self.other_doctor
        )

        response = self.client.post(
            self.url,
            {"content": "Cross-team update"},
            format="json"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        comment = Comment.objects.get(
            pk=response.data["id"]
        )

        self.assertEqual(
            comment.author_id,
            self.other_doctor.pk
        )

        self.assertEqual(
            comment.case_id,
            self.case.pk
        )

    # --------------------------------------------------
    # TEST 15: Unsupported HTTP methods
    # --------------------------------------------------

    def test_put_and_delete_are_not_supported(self):
        put = self.client.put(
            self.url,
            {"content": "Changed"},
            format="json"
        )

        delete = self.client.delete(self.url)

        self.assertEqual(
            put.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED
        )

        self.assertEqual(
            delete.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED
        )

        self.assertEqual(Comment.objects.count(), 0)

    # --------------------------------------------------
    # TEST 16: Preserve history after author deletion
    # --------------------------------------------------

    def test_comment_history_remains_after_non_creator_author_deleted(self):
        User = get_user_model()

        temporary_author = User.objects.create_user(
            email="comments.temporary@example.test",
            name="Temporary Author",
            password="test-password-123!",
            is_active=True,
            approval_status="approved",
        )

        comment = Comment.objects.create(
            case=self.case,
            author=temporary_author,
            content="Historical handoff note",
        )

        temporary_author.delete()
        comment.refresh_from_db()

        self.assertIsNone(comment.author_id)

        self.assertEqual(
            comment.content,
            "Historical handoff note"
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertEqual(
            response.data["comments"][0]["author"],
            None
        )

    # Notification tests for the updated comment POST endpoint.

    def make_task(self, assignee, task_status=Task.Status.ASSIGNED, case=None):
        # Direct ORM creation isolates comment tests from task creation events.
        case = case if case is not None else self.case
        return Task.objects.create(
            case=case,
            title="Comment notification test task",
            assigned_department=case.lead_department,
            original_assigner=case.created_by,
            current_assignee=assignee,
            status=task_status,
        )

    def assert_comment_notifications(self, *recipients):
        expected = [
            (recipient.pk, f"A new comment was added to case {self.case.pk}.", False)
            for recipient in recipients
        ]
        actual = Notification.objects.values_list("recipient_id", "message", "is_read")
        # assertCountEqual checks exact rows, including duplicates, without relying on set order.
        self.assertCountEqual(actual, expected)

    def test_comment_notifies_creator_when_another_user_posts(self):
        self.client.force_authenticate(user=self.other_doctor)
        response = self.client.post(self.url, {"content": "New update"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assert_comment_notifications(self.doctor)

    def test_comment_notifies_only_eligible_active_assignees_once(self):
        User = get_user_model()
        active_users = [
            User.objects.create_user(
                email=f"comments.active.{i}@example.test",
                name=f"Active Assignee {i}",
                password="test-password-123!",
                is_active=True,
                approval_status="approved",
            )
            for i in range(2)
        ]
        # All three active statuses count. Two tasks for one user still give one alert.
        self.make_task(self.other_doctor, Task.Status.ASSIGNED)
        self.make_task(self.other_doctor, Task.Status.IN_PROGRESS)
        self.make_task(active_users[0], Task.Status.BLOCKED)
        self.make_task(active_users[0], Task.Status.COMPLETED)
        self.make_task(active_users[1], Task.Status.COMPLETED)
        self.make_task(active_users[1], Task.Status.CANCELLED)
        self.make_task(active_users[1], case=self.other_case)
        self.make_task(self.pending_user)
        self.make_task(self.rejected_user)
        self.make_task(self.inactive_user)
        self.make_task(self.doctor)  # Actor is also an assignee.

        response = self.client.post(self.url, {"content": "Staff update"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assert_comment_notifications(self.other_doctor, active_users[0])

    def test_creator_and_assignee_overlap_does_not_duplicate_notification(self):
        self.make_task(self.doctor)
        self.make_task(self.other_doctor)
        self.client.force_authenticate(user=self.other_doctor)
        response = self.client.post(self.url, {"content": "Assigned user update"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assert_comment_notifications(self.doctor)

    def test_comment_without_other_recipients_still_succeeds(self):
        response = self.client.post(self.url, {"content": "My own note"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Comment.objects.count(), 1)
        self.assert_comment_notifications()

    def test_invalid_forbidden_and_read_requests_do_not_notify(self):
        self.make_task(self.other_doctor)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response = self.client.post(self.url, {"content": ""}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.client.force_authenticate(user=self.pending_user)
        response = self.client.post(self.url, {"content": "Forbidden"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(user=self.doctor)
        self.case.status = Case.Status.CLOSED
        self.case.save(update_fields=["status"])
        response = self.client.post(self.url, {"content": "Closed"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(Comment.objects.count(), 0)
        self.assert_comment_notifications()

    def test_comment_broadcast_is_deferred_and_targets_recipient_group(self):
        self.make_task(self.other_doctor)
        with patch("collaboration.services.notifications.get_channel_layer") as layer, \
             patch("collaboration.services.notifications.async_to_sync") as adapter:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                response = self.client.post(self.url, {"content": "Live update"}, format="json")
                self.assertEqual(response.status_code, status.HTTP_201_CREATED)
                self.assert_comment_notifications(self.other_doctor)
                layer.assert_not_called()
            self.assertEqual(len(callbacks), 1)
            layer.assert_called_once_with()
            adapter.assert_called_once_with(layer.return_value.group_send)
            adapter.return_value.assert_called_once_with(
                f"user.{self.other_doctor.pk}",
                {"type": "notification.message", "message": f"A new comment was added to case {self.case.pk}."},
            )

    def test_notification_failure_rolls_back_comment_and_previous_notification(self):
        # A third approved user posts: creator and assignee are both recipients.
        author = get_user_model().objects.create_user(
            email="comments.rollback@example.test",
            name="Rollback Author",
            password="test-password-123!",
            is_active=True,
            approval_status="approved",
        )
        self.make_task(self.other_doctor)
        self.client.force_authenticate(user=author)
        first_notification = []

        def fail_second_event(**kwargs):
            if first_notification:
                raise RuntimeError("simulated notification failure")
            notification = handle_event(**kwargs)
            first_notification.append(notification.pk)
            return notification

        with patch("collaboration.views.handle_event", side_effect=fail_second_event) as event, \
             patch("collaboration.services.notifications.get_channel_layer") as layer:
            with self.captureOnCommitCallbacks(execute=True) as callbacks:
                with self.assertRaisesRegex(RuntimeError, "simulated notification failure"):
                    self.client.post(self.url, {"content": "Rollback note"}, format="json")
            self.assertEqual(event.call_count, 2)
            self.assertEqual(len(first_notification), 1)
            self.assertEqual(len(callbacks), 0)
            layer.assert_not_called()
        self.assertEqual(Comment.objects.count(), 0)
        self.assert_comment_notifications()
