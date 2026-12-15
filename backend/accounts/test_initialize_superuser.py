import os
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from queue import Queue
from time import monotonic, sleep
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from collaboration.models import Comment, Notification
from organizations.models import Department, DepartmentMembership, Role
from workflow.models import Blocker, Case, Task


User = get_user_model()
BOOTSTRAP = {
    "DJANGO_SUPERUSER_EMAIL": "initial@EXAMPLE.test",
    "DJANGO_SUPERUSER_NAME": "Bootstrap Test Operator",
    "DJANGO_SUPERUSER_PASSWORD": "Synthetic!96-Optical",
}


def initialize(**env):
    output = StringIO()
    with patch.dict(os.environ, {**BOOTSTRAP, **env}):
        call_command("initialize_superuser", stdout=output)
    return output.getvalue()


@override_settings(DEBUG=False)
class InitializeSuperuserTests(TestCase):
    def test_fresh_database_initializes_only_superuser_and_system_data(self):
        output = initialize()

        user = User.objects.get()
        self.assertEqual(user.email, "initial@example.test")
        self.assertEqual(user.name, BOOTSTRAP["DJANGO_SUPERUSER_NAME"])
        self.assertTrue(user.check_password(BOOTSTRAP["DJANGO_SUPERUSER_PASSWORD"]))
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertEqual(user.approval_status, "approved")
        self.assertIsNone(user.requested_department_id)
        self.assertIsNone(user.requested_role_id)
        self.assertFalse(user.groups.exists())
        self.assertFalse(user.user_permissions.exists())
        self.assertCountEqual(
            Role.objects.values_list("name", flat=True), ("Doctor", "Nurse", "Administrator"),
        )
        for model in (Department, DepartmentMembership, Case, Task, Blocker, Comment, Notification):
            with self.subTest(model=model):
                self.assertFalse(model.objects.exists())
        for value in BOOTSTRAP.values():
            self.assertNotIn(value, output)

    def test_repeated_startup_preserves_accounts_and_relationships(self):
        initialize()
        initial = User.objects.get()
        user = User.objects.create_user("existing@example.test", name="Existing user")
        department = Department.objects.create(name="Existing department")
        membership = DepartmentMembership.objects.create(
            user=initial, department=department, role=Role.objects.get(name="Administrator"),
        )
        group = Group.objects.create(name="Existing group")
        permission = Permission.objects.filter(content_type__app_label="accounts").first()
        initial.groups.add(group)
        initial.user_permissions.add(permission)
        initial.name = "Updated name"
        initial.email = "updated@example.test"
        initial.set_password("Rotated!37-Window")
        initial.save(update_fields=["name", "email", "password"])
        records = list(User.objects.order_by("pk").values())

        initialize()
        initialize(
            DJANGO_SUPERUSER_EMAIL=user.email,
            DJANGO_SUPERUSER_NAME="New identity",
            DJANGO_SUPERUSER_PASSWORD="Different!37-Window",
        )
        initialize(**dict.fromkeys(BOOTSTRAP, ""))

        self.assertEqual(list(User.objects.order_by("pk").values()), records)
        self.assertTrue(initial.groups.filter(pk=group.pk).exists())
        self.assertTrue(initial.user_permissions.filter(pk=permission.pk).exists())
        self.assertTrue(DepartmentMembership.objects.filter(pk=membership.pk, user=initial).exists())

    def test_missing_credentials_leave_database_empty(self):
        for key in BOOTSTRAP:
            with self.subTest(key=key):
                with self.assertRaisesMessage(CommandError, "required on an empty database"):
                    initialize(**{key: ""})
                self.assertFalse(User.objects.exists())

    def test_invalid_credentials_leave_database_empty(self):
        for key, value in (
            ("DJANGO_SUPERUSER_EMAIL", "malformed@example"),
            ("DJANGO_SUPERUSER_EMAIL", "a" * 245 + "@example.test"),
            ("DJANGO_SUPERUSER_NAME", "n" * 101),
            ("DJANGO_SUPERUSER_PASSWORD", "123"),
        ):
            with self.subTest(key=key):
                with self.assertRaisesMessage(CommandError, "Invalid initial Superuser credentials") as error:
                    initialize(**{key: value})
                self.assertNotIn(value, str(error.exception))
                self.assertFalse(User.objects.exists())

    def test_populated_database_without_usable_superuser_is_unchanged(self):
        user = User.objects.create_user(
            BOOTSTRAP["DJANGO_SUPERUSER_EMAIL"], name="Existing regular user",
            is_active=True, approval_status="approved",
        )
        self._assert_existing_users_unchanged()

        user.is_staff = True
        user.is_superuser = True
        user.save(update_fields=["is_staff", "is_superuser"])
        # The account still has an unusable password.
        self._assert_existing_users_unchanged()

        user.set_password("Synthetic!96-Passable")
        user.is_active = False
        user.save(update_fields=["password", "is_active"])
        self._assert_existing_users_unchanged()

    def _assert_existing_users_unchanged(self):
        records = list(User.objects.order_by("pk").values())
        with self.assertRaisesMessage(CommandError, "no usable Superuser"):
            initialize()
        self.assertEqual(list(User.objects.order_by("pk").values()), records)

    def test_superuser_can_log_in_create_first_department_and_approve_staff(self):
        initialize()
        admin = User.objects.get()
        client = APIClient(enforce_csrf_checks=True)
        applicant = APIClient(enforce_csrf_checks=True)

        def post(client, route, data, **kwargs):
            csrf = client.get(reverse("csrf")).json()["csrf_token"]
            return client.post(
                reverse(route, kwargs=kwargs), data, format="json", HTTP_X_CSRFTOKEN=csrf,
            )

        response = post(client, "login", {
            "email": admin.email, "password": BOOTSTRAP["DJANGO_SUPERUSER_PASSWORD"],
        })
        self.assertEqual(response.status_code, 200)
        response = post(client, "department-list-create", {
            "name": "First department", "description": "First configured department",
            "administrator": admin.pk,
        })
        self.assertEqual(response.status_code, 201)
        department = Department.objects.get()
        self.assertTrue(DepartmentMembership.objects.filter(
            department=department, user=admin, role__name="Administrator",
        ).exists())

        for role in Role.objects.filter(name__in=["Doctor", "Nurse"]):
            with self.subTest(role=role.name):
                credentials = {
                    "email": f"{role.name.lower()}@example.test", "password": "Synthetic!40-Bridge",
                }
                response = post(applicant, "register", {
                    **credentials, "name": f"New {role.name}",
                    "requested_department": department.pk, "requested_role": role.pk,
                })
                self.assertEqual(response.status_code, 201)
                user = User.objects.get(email=credentials["email"], approval_status="pending")
                response = post(client, "approve-registration", {}, user_id=user.pk)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(DepartmentMembership.objects.filter(
                    department=department, user=user, role=role,
                ).exists())
                self.assertEqual(post(applicant, "login", credentials).status_code, 200)
                applicant.logout()


@override_settings(DEBUG=False)
class InitializeSuperuserConcurrencyTests(TransactionTestCase):
    def test_concurrent_initializers_serialize_before_checking_for_users(self):
        worker_pid = Queue()

        def contender():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '10s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    worker_pid.put(cursor.fetchone()[0])
                return initialize(DJANGO_SUPERUSER_EMAIL="contender@example.test")
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    owner_pid = cursor.fetchone()[0]
                self.assertIn("Initial Superuser created", initialize())
                result = pool.submit(contender)
                pid = worker_pid.get(timeout=5)
                self.assertNotEqual(pid, owner_pid)
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_blocking_pids(%s)", [pid])
                        if owner_pid in cursor.fetchone()[0]:
                            break
                    sleep(0.02)
                else:
                    self.fail("The second initializer did not wait on the first transaction.")
            self.assertIn("already exists", result.result(timeout=10))

        user = User.objects.get()
        self.assertTrue(user.is_superuser)
        self.assertEqual(user.email, "initial@example.test")
