from unittest.mock import patch

from django.db import IntegrityError
from django.test import TestCase

from rest_framework.test import APIClient

from accounts.models import User

from .models import Department, Role
from .serializers import DepartmentCreateSerializer


class DepartmentIntegrityErrorTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.administrator = User.objects.create(
            name="Test Administrator",
            email="administrator@example.test",
            is_active=True,
            is_superuser=True,
            approval_status="approved",
        )

        Role.objects.get_or_create(
            name="Administrator"
        )

        cls.department = Department.objects.create(
            name="Emergency"
        )

    def setUp(self):
        self.client = APIClient()

        self.client.force_authenticate(
            user=self.administrator
        )

    def test_create_name_constraint_violation(self):
        original_save = DepartmentCreateSerializer.save

        def conflicting_save(serializer, *args, **kwargs):
            serializer.validated_data["name"] = "emergency"

            return original_save(
                serializer,
                *args,
                **kwargs
            )

        with patch.object(
            DepartmentCreateSerializer,
            "save",
            autospec=True,
            side_effect=conflicting_save,
        ):
            response = self.client.post(
                "/api/auth/departments/",
                {
                    "name": "Cardiology",
                    "administrator": self.administrator.id,
                },
                format="json",
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)

        self.assertEqual(
            Department.objects.filter(
                name__iexact="emergency"
            ).count(),
            1,
        )

    def test_create_exact_name_constraint_violation(self):
        original_save = DepartmentCreateSerializer.save

        def conflicting_save(serializer, *args, **kwargs):
            serializer.validated_data["name"] = "Emergency"

            return original_save(
                serializer,
                *args,
                **kwargs
            )

        with patch.object(
            DepartmentCreateSerializer,
            "save",
            autospec=True,
            side_effect=conflicting_save,
        ):
            response = self.client.post(
                "/api/auth/departments/",
                {
                    "name": "Cardiology",
                    "administrator": self.administrator.id,
                },
                format="json",
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)

    def test_unrelated_integrity_error_is_not_hidden(self):
        with patch.object(
            DepartmentCreateSerializer,
            "save",
            side_effect=IntegrityError(
                "Unrelated database error"
            ),
        ):
            with self.assertRaises(IntegrityError):
                self.client.post(
                    "/api/auth/departments/",
                    {
                        "name": "Cardiology",
                        "administrator": self.administrator.id,
                    },
                    format="json",
                )