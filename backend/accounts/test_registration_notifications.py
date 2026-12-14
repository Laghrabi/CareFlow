from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from collaboration.models import Notification
from organizations.models import Department, DepartmentMembership, Role


class RegistrationNotificationTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.department = Department.objects.create(name="Emergency")
        cls.nurse_role = Role.objects.get(name="Nurse")
        cls.admin_role = Role.objects.get(name="Administrator")
        cls.admin = get_user_model().objects.create_user(
            email="administrator@example.test", name="Administrator",
            approval_status="approved", is_active=True,
        )

    @property
    def payload(self):
        return {
            "name": "New Staff",
            "email": "applicant@example.test",
            "password": "SecurePassword123!",
            "requested_department": self.department.pk,
            "requested_role": self.nurse_role.pk,
        }

    def register(self, **overrides):
        return self.client.post(
            reverse("register"), self.payload | overrides, format="json"
        )

    def appoint(self, user, department=None):
        DepartmentMembership.objects.create(
            user=user, department=department or self.department, role=self.admin_role
        )

    def test_registration_notifies_only_requested_department_administrator(self):
        self.appoint(self.admin)
        other = get_user_model().objects.create_user(
            email="other@example.test", name="Other", approval_status="approved", is_active=True,
        )
        self.appoint(other, Department.objects.create(name="Cardiology"))

        response = self.register()

        applicant = get_user_model().objects.get(email=self.payload["email"])
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data, {
            "message": "Registration successful. Awaiting administrator approval.",
            "id": applicant.pk,
        })
        self.assertEqual(applicant.approval_status, "pending")
        self.assertFalse(applicant.is_active)
        notification = Notification.objects.get()
        self.assertEqual(notification.recipient, self.admin)
        self.assertEqual(
            notification.message,
            "A new registration request was submitted for Emergency.",
        )
        self.assertFalse(notification.is_read)

        self.client.force_authenticate(user=self.admin)
        approval = self.client.post(
            reverse("approve-registration", kwargs={"user_id": applicant.pk})
        )
        self.assertEqual(approval.status_code, 200)
        self.assertEqual(Notification.objects.count(), 1)

    def test_ineligible_administrator_does_not_prevent_registration(self):
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])
        self.appoint(self.admin)
        self.assertEqual(self.register().status_code, 201)
        self.assertFalse(Notification.objects.exists())

    def test_ambiguous_administrators_are_logged_without_personal_information(self):
        self.appoint(self.admin)
        second = get_user_model().objects.create_user(
            email="second@example.test", name="Second Admin", approval_status="approved", is_active=True,
        )
        self.appoint(second)
        with self.assertLogs("accounts.views", level="WARNING") as logs:
            self.assertEqual(self.register().status_code, 201)
        self.assertEqual(logs.records[0].getMessage(), (
            f"Multiple eligible administrators for department {self.department.pk}; "
            "registration notification skipped."
        ))
        self.assertFalse(Notification.objects.exists())

    def test_invalid_and_duplicate_registrations_do_not_emit(self):
        self.appoint(self.admin)
        self.assertEqual(self.register(name="").status_code, 400)
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(self.register().status_code, 201)
        self.assertEqual(self.register().status_code, 400)
        self.assertEqual(Notification.objects.count(), 1)

    def test_notification_persistence_failure_rolls_back_registration(self):
        self.appoint(self.admin)
        with patch.object(Notification.objects, "create", side_effect=RuntimeError):
            with self.captureOnCommitCallbacks() as callbacks:
                with self.assertRaises(RuntimeError):
                    self.register()
        self.assertFalse(get_user_model().objects.filter(email=self.payload["email"]).exists())
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(callbacks, [])
