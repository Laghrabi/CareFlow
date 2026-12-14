from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import close_old_connections, connection
from django.test import Client
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from organizations.models import Department, DepartmentMembership, Role

from .models import User
from .serializers import AdminStaffEditSerializer


class AdminStaffEditTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.own = Department.objects.create(name="Own")
        cls.other = Department.objects.create(name="Other")
        cls.nurse = Role.objects.get(name="Nurse")
        cls.doctor = Role.objects.get(name="Doctor")
        cls.admin_role = Role.objects.get(name="Administrator")
        cls.root = User.objects.create_superuser("root@example.test", "test-password", name="Root")
        cls.admin = cls.make_user("admin", cls.own, cls.admin_role)
        cls.clinician = cls.make_user("clinician", cls.own, cls.nurse)
        cls.inactive = cls.make_user("inactive", cls.own, cls.nurse, is_active=False)
        cls.outside = cls.make_user("outside", cls.other, cls.nurse)
        cls.peer = cls.make_user("peer", cls.other, cls.admin_role)
        cls.doctor_user = cls.make_user("doctor", cls.own, cls.doctor)
        cls.pending = cls.make_user("pending", cls.own, cls.nurse, approval_status="pending")
        cls.rejected = cls.make_user("rejected", cls.own, cls.nurse, approval_status="rejected")
        DepartmentMembership.objects.create(user=cls.peer, department=cls.own, role=cls.nurse)
        DepartmentMembership.objects.create(user=cls.root, department=cls.own, role=cls.nurse)

    @classmethod
    def make_user(cls, name, department, role, **overrides):
        user = User.objects.create_user(
            f"{name}@example.test", "test-password", name=name,
            requested_role=cls.nurse, requested_department=department,
            **({"approval_status": "approved", "is_active": True} | overrides),
        )
        DepartmentMembership.objects.create(user=user, department=department, role=role)
        return user

    def edit(self, actor, target, data=None):
        self.client.force_authenticate(actor)
        return self.client.patch(
            reverse("admin-staff-edit", args=[target.pk]),
            {"name": "Changed"} if data is None else data,
            format="json",
        )

    def test_authorization_matrix(self):
        cases = (
            (None, self.clinician, 403),
            (self.clinician, self.inactive, 403),
            (self.doctor_user, self.clinician, 403),
            (self.inactive, self.clinician, 403),
            (self.pending, self.clinician, 403),
            (self.rejected, self.clinician, 403),
            (self.admin, self.clinician, 200),
            (self.admin, self.inactive, 200),
            (self.admin, self.outside, 403),
            (self.admin, self.peer, 403),
            (self.admin, self.root, 403),
            (self.admin, self.admin, 403),
            (self.root, self.root, 403),
            (self.root, self.peer, 200),
            (self.root, self.outside, 200),
            (self.root, self.inactive, 200),
            (self.root, self.pending, 404),
            (self.root, self.rejected, 404),
            (self.admin, self.pending, 404),
            (self.admin, self.rejected, 404),
        )
        for actor, target, expected in cases:
            with self.subTest(actor=actor, target=target):
                self.assertEqual(self.edit(actor, target).status_code, expected)

    def test_any_managed_membership_grants_scope_and_directory_matches(self):
        DepartmentMembership.objects.create(user=self.outside, department=self.own, role=self.nurse)
        self.client.force_authenticate(self.admin)
        response = self.client.get(reverse("staff-list"))
        capabilities = {row["id"]: row["can_edit"] for row in response.data}
        self.assertTrue(capabilities[self.outside.pk])
        self.assertTrue(capabilities[self.inactive.pk])
        self.assertFalse(capabilities[self.root.pk])
        self.assertFalse(capabilities[self.peer.pk])
        self.assertFalse(capabilities[self.admin.pk])
        self.assertEqual(self.edit(self.admin, self.outside).status_code, 200)
        self.client.force_authenticate(self.clinician)
        self.assertTrue(all("can_edit" not in row for row in self.client.get(reverse("staff-list")).data))

    def test_losing_administrator_role_invalidates_earlier_capability(self):
        self.client.force_authenticate(self.admin)
        rows = self.client.get(reverse("staff-list")).data
        self.assertTrue(next(row["can_edit"] for row in rows if row["id"] == self.clinician.pk))
        DepartmentMembership.objects.filter(user=self.admin).update(role=self.nurse)
        self.assertEqual(self.edit(self.admin, self.clinician).status_code, 403)

    def test_invalid_fields_are_rejected_without_writes(self):
        for payload in (
            {"name": " "}, {"name": "x" * 101}, {"email": "invalid"},
            {"email": self.outside.email}, {"name": "New", "is_superuser": True}, {},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.edit(self.root, self.clinician, payload).status_code, 400)
        self.clinician.refresh_from_db()
        self.assertEqual(self.clinician.name, "clinician")
        self.assertFalse(self.clinician.is_superuser)

    def test_edit_preserves_other_fields_and_existing_session(self):
        existing = Client()
        existing.force_login(self.clinician)
        original = User.objects.filter(pk=self.clinician.pk).values().get()
        memberships = list(DepartmentMembership.objects.filter(user=self.clinician).values())
        response = self.edit(
            self.root, self.clinician, {"name": " New Name ", "email": "New@EXAMPLE.TEST"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"id": self.clinician.pk, "name": "New Name", "email": "New@example.test"})
        self.assertEqual(
            User.objects.filter(pk=self.clinician.pk).values().get(),
            original | {"name": "New Name", "email": "New@example.test"},
        )
        self.assertEqual(list(DepartmentMembership.objects.filter(user=self.clinician).values()), memberships)
        self.assertEqual(existing.get(reverse("me")).json()["email"], "New@example.test")
        fresh = APIClient()
        self.assertEqual(fresh.post(reverse("login"), {
            "email": self.clinician.email, "password": "test-password",
        }, format="json").status_code, 401)
        self.assertEqual(fresh.post(reverse("login"), {
            "email": "New@example.test", "password": "test-password",
        }, format="json").status_code, 200)

    def test_edit_requires_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.root)
        self.assertEqual(client.patch(
            reverse("admin-staff-edit", args=[self.clinician.pk]),
            {"name": "Changed"}, format="json",
        ).status_code, 403)


class AdminStaffEditRaceTests(APITransactionTestCase):
    def test_database_resolves_simultaneous_duplicate_email(self):
        first = User.objects.create_superuser("first@example.test", "test-password", name="First")
        second = User.objects.create_superuser("second@example.test", "test-password", name="Second")
        targets = [
            User.objects.create_user(f"staff{i}@example.test", name="Staff", approval_status="approved")
            for i in range(2)
        ]
        barrier = Barrier(2)
        original_update = AdminStaffEditSerializer.update

        def synchronized_update(serializer, instance, validated_data):
            barrier.wait(timeout=10)
            return original_update(serializer, instance, validated_data)

        def write(actor, target):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(actor)
                return client.patch(
                    reverse("admin-staff-edit", args=[target.pk]),
                    {"email": "shared@example.test"}, format="json",
                )
            finally:
                connection.close()

        with patch.object(AdminStaffEditSerializer, "update", synchronized_update):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = [pool.submit(write, actor, target) for actor, target in zip((first, second), targets)]
                responses = [result.result(timeout=15) for result in results]
        self.assertCountEqual([response.status_code for response in responses], [200, 400])
        self.assertEqual(User.objects.filter(email="shared@example.test").count(), 1)
        failure = next(response for response in responses if response.status_code == 400)
        self.assertIn("email", failure.data)
