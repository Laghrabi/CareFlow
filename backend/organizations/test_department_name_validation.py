from django.test import TestCase

from accounts.models import User

from .models import Department
from .serializers import DepartmentCreateSerializer


class DepartmentNameValidationTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.department = Department.objects.create(
            name="Emergency"
        )

        cls.administrator = User.objects.create(
            name="Test Administrator",
            email="administrator@example.test",
            is_active=True,
            is_superuser=True,
            approval_status="approved",
        )

    def test_create_duplicate_name(self):
        serializer = DepartmentCreateSerializer(
            data={
                "name": "Emergency",
                "administrator": self.administrator.id,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("name", serializer.errors)

    def test_create_duplicate_name_lowercase(self):
        serializer = DepartmentCreateSerializer(
            data={
                "name": "emergency",
                "administrator": self.administrator.id,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("name", serializer.errors)

    def test_create_duplicate_name_uppercase(self):
        serializer = DepartmentCreateSerializer(
            data={
                "name": "EMERGENCY",
                "administrator": self.administrator.id,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("name", serializer.errors)

    def test_create_duplicate_name_with_spaces(self):
        serializer = DepartmentCreateSerializer(
            data={
                "name": " Emergency ",
                "administrator": self.administrator.id,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("name", serializer.errors)

    def test_create_unique_name(self):
        serializer = DepartmentCreateSerializer(
            data={
                "name": "Cardiology",
                "administrator": self.administrator.id,
            }
        )

        self.assertTrue(
            serializer.is_valid(),
            serializer.errors
        )

    def test_inactive_department_name_is_reserved(self):
        self.department.is_active = False
        self.department.save(update_fields=["is_active"])

        serializer = DepartmentCreateSerializer(
            data={
                "name": "emergency",
                "administrator": self.administrator.id,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("name", serializer.errors)