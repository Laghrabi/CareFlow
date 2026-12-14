from rest_framework.test import APITestCase, APIClient
from django.contrib.auth import get_user_model
from rest_framework import status
from django.test import TestCase, Client, override_settings
import json
from django.contrib.auth.models import AnonymousUser
from django.urls import reverse
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError
from organizations.models import (
    Department,
    Role,
    DepartmentMembership,
    RolePermission,
)
from unittest.mock import patch
from .permissions import can_manage_department
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from .permissions import (
    can_participate_in_tasks,
    can_receive_new_tasks,
)


class AuthenticationTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.password = "Sara123!Test"
        self.user = User.objects.create_user("sara@example.com", "Sara123!Test", name="Sara",
                                             is_active=True, approval_status="approved")
    
    # 1. Login succeeds with valid credentials
    def test_login_success(self):
        response = self.client.post(
            "/api/auth/login/",
            {
                "email": self.user.email,
                "password": "Sara123!Test"
            },
            format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["message"], "Login successful.")
        self.assertIn("sessionid", self.client.cookies)
    
    # 2. CSRF endpoint returns a token
    def test_csrf_token_endpoint(self):
        response = self.client.get("/api/auth/csrf/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("csrf_token", response.json())
        self.assertIn("csrftoken", response.cookies)
    
    # 3. Login fails with an incorrect password
    def test_login_invalid_password(self):
        response = self.client.post(
            "/api/auth/login/",
            {
                "email": self.user.email,
                "password": "WrongPassword"
            },
            format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
    
    # 4. Inactive accounts cannot log in
    def test_login_inactive_user(self):
        self.user.is_active = False
        self.user.save()

        response = self.client.post(
            "/api/auth/login/",
            {
                "email": self.user.email,
                "password": self.password
            },
            format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            response.data["error"],
            "Your account is disabled."
        )
    
    # 5. Authenticated users can access /me/
    def test_me_authenticated(self):
        self.client.post(
            "/api/auth/login/",
            {
                "email": self.user.email,
                "password": self.password
            },
            format="json"
        )

        response = self.client.get("/api/auth/me/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], self.user.id)
        self.assertEqual(response.data["name"], self.user.name)
        self.assertEqual(response.data["email"], self.user.email)
        self.assertNotIn("password", response.data)
    
    # 6. Unauthenticated users cannot access /me/
    def test_me_unauthenticated(self):
        response = self.client.get("/api/auth/me/")

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
    
    # 7. Logout invalidates the session
    def test_logout_invalidates_session(self):
        login_response = self.client.post(
            "/api/auth/login/",
            {
                "email": self.user.email,
                "password": self.password
            },
            format="json"
        )

        self.assertEqual(login_response.status_code, status.HTTP_200_OK)

        response = self.client.post("/api/auth/logout/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["message"], "Logout successful")

        me_response = self.client.get("/api/auth/me/")

        self.assertEqual(me_response.status_code, status.HTTP_403_FORBIDDEN)
    
    # 8. Login rejects requests without CSRF protection
    def test_login_requires_csrf(self):
        client = APIClient(enforce_csrf_checks=True)

        response = client.post(
            "/api/auth/login/",
            {
                "email": self.user.email,
                "password": self.password
            },
            format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
    
    # 9. Logout rejects requests without a CSRF token
    def test_logout_requires_csrf(self):
        client = APIClient(enforce_csrf_checks=True)

        csrf_response = client.get("/api/auth/csrf/")
        csrf_token = csrf_response.json()["csrf_token"]

        login_response = client.post(
            "/api/auth/login/",
            {
                "email": self.user.email,
                "password": self.password
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token
        )

        self.assertEqual(login_response.status_code, status.HTTP_200_OK)

        logout_response = client.post("/api/auth/logout/")

        self.assertEqual(logout_response.status_code, status.HTTP_403_FORBIDDEN)

        me_response = client.get("/api/auth/me/")

        self.assertEqual(me_response.status_code, status.HTTP_200_OK)
    
    # 10. Login and logout succeed with valid CSRF tokens
    def test_login_logout_with_valid_csrf(self):
        client = APIClient(enforce_csrf_checks=True)

        csrf_response = client.get("/api/auth/csrf/")
        csrf_token = csrf_response.json()["csrf_token"]

        login_response = client.post(
            "/api/auth/login/",
            {
                "email": self.user.email,
                "password": self.password
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token
        )

        self.assertEqual(login_response.status_code, status.HTTP_200_OK)

        csrf_response = client.get("/api/auth/csrf/")
        csrf_token = csrf_response.json()["csrf_token"]

        logout_response = client.post(
            "/api/auth/logout/",
            HTTP_X_CSRFTOKEN=csrf_token
        )

        self.assertEqual(logout_response.status_code, status.HTTP_200_OK)

        me_response = client.get("/api/auth/me/")

        self.assertEqual(me_response.status_code, status.HTTP_403_FORBIDDEN)


class UserManagerTests(TestCase):

    def test_create_user_without_email(self):
        User = get_user_model()

        with self.assertRaisesMessage(ValueError, "An email address is required"):
            User.objects.create_user(
                email=None,
                password="Sara123!Test",
                name="Sara"
            )

    def test_create_user_without_name(self):
        User = get_user_model()

        with self.assertRaisesMessage(ValueError, "A name is required"):
            User.objects.create_user(
                email="sara@example.com",
                password="Sara123!Test"
            )

    def test_create_superuser_without_staff_permission(self):
        User = get_user_model()

        with self.assertRaisesMessage(ValueError, "Superuser must have is_staff=True"):
            User.objects.create_superuser(
                email="admin@example.com",
                password="Admin123!Test",
                name="Admin",
                is_staff=False
            )

    def test_create_superuser_without_superuser_permission(self):
        User = get_user_model()

        with self.assertRaisesMessage(ValueError, "Superuser must have is_superuser=True"):
            User.objects.create_superuser(
                email="admin@example.com",
                password="Admin123!Test",
                name="Admin",
                is_superuser=False
            )


class RegistrationTests(TestCase):

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.User = get_user_model()

        self.register_url = "/api/auth/register/"
        self.login_url = "/api/auth/login/"
        self.csrf_url = "/api/auth/csrf/"

        self.emergency = Department.objects.create(
            name="Emergency",
            description="Emergency medical services",
        )

        self.nurse = Role.objects.get(name="Nurse")

        self.valid_data = {
            "name": "Sara",
            "email": "sara.new@example.com",
            "password": "SecurePassword123!",
            "requested_department": self.emergency.id,
            "requested_role": self.nurse.id,
        }

    # =====================================================
    # Helpers
    # =====================================================

    def get_csrf_token(self):
        response = self.client.get(self.csrf_url)

        self.assertEqual(response.status_code, 200)
        self.assertIn("csrftoken", self.client.cookies)

        return response.json()["csrf_token"]

    def register(self, data=None, include_csrf=True):
        if data is None:
            data = self.valid_data.copy()

        headers = {}

        if include_csrf:
            headers["HTTP_X_CSRFTOKEN"] = self.get_csrf_token()

        return self.client.post(
            self.register_url,
            data=json.dumps(data),
            content_type="application/json",
            **headers
        )

    def login(self, email, password):
        return self.client.post(
            self.login_url,
            data=json.dumps({
                "email": email,
                "password": password,
            }),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.get_csrf_token(),
        )

    # =====================================================
    # 1. Successful registration
    # =====================================================

    def test_successful_registration(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)

        user = self.User.objects.get(
            email=self.valid_data["email"]
        )

        self.assertEqual(user.name, "Sara")
        self.assertEqual(user.approval_status, "pending")
        self.assertFalse(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        self.assertEqual(
            user.requested_department,
            self.emergency
        )

        self.assertEqual(
            user.requested_role,
            self.nurse
        )

        self.assertEqual(response.json()["id"], user.id)

        self.assertEqual(
            response.json()["message"],
            "Registration successful. Awaiting administrator approval."
        )

        self.assertEqual(self.User.objects.count(), 1)

    def test_registration_does_not_create_membership(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)

        user = self.User.objects.get(
            email=self.valid_data["email"]
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=user
            ).exists()
        )

        self.assertEqual(user.approval_status, "pending")
        self.assertFalse(user.is_active)

    # =====================================================
    # 2. Password security
    # =====================================================

    def test_password_is_hashed(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)

        user = self.User.objects.get(
            email=self.valid_data["email"]
        )

        self.assertNotEqual(
            user.password,
            self.valid_data["password"]
        )

        self.assertTrue(
            user.check_password(self.valid_data["password"])
        )

    def test_password_is_not_returned(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)

        user = self.User.objects.get(
            email=self.valid_data["email"]
        )

        self.assertNotIn("password", response.json())

        self.assertNotIn(
            self.valid_data["password"],
            response.content.decode()
        )

        self.assertNotIn(
            user.password,
            response.content.decode()
        )

    # =====================================================
    # 3. Prevent privilege escalation
    # =====================================================

    def test_client_cannot_assign_admin_privileges(self):
        data = self.valid_data.copy()

        data.update({
            "is_active": True,
            "is_staff": True,
            "is_superuser": True,
            "approval_status": "approved",
        })

        response = self.register(data)

        self.assertEqual(response.status_code, 201)

        user = self.User.objects.get(
            email=self.valid_data["email"]
        )

        self.assertFalse(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(user.approval_status, "pending")

    def test_administrator_role_cannot_be_requested(self):
        admin_role = Role.objects.create(
            name="Hospital Administrator",
            description="Reserved administrator role.",
        )

        data = self.valid_data.copy()
        data["requested_role"] = admin_role.id

        response = self.register(data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("requested_role", response.json())
        self.assertEqual(self.User.objects.count(), 0)

    # =====================================================
    # 4. Login restrictions
    # =====================================================

    def test_pending_user_cannot_login(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)

        login_response = self.login(
            self.valid_data["email"],
            self.valid_data["password"]
        )

        self.assertEqual(login_response.status_code, 403)

        self.assertEqual(
            login_response.json()["error"],
            "Your account is awaiting administrator approval."
        )

    def test_approved_user_can_login(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)

        user = self.User.objects.get(
            email=self.valid_data["email"]
        )

        user.approval_status = "approved"
        user.is_active = True

        user.save(
            update_fields=["approval_status", "is_active"]
        )

        login_response = self.login(
            self.valid_data["email"],
            self.valid_data["password"]
        )

        self.assertEqual(login_response.status_code, 200)

    def test_pending_user_cannot_login_even_if_active(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)

        user = self.User.objects.get(
            email=self.valid_data["email"]
        )

        user.is_active = True
        user.save(update_fields=["is_active"])

        login_response = self.login(
            self.valid_data["email"],
            self.valid_data["password"]
        )

        self.assertEqual(login_response.status_code, 403)

        self.assertEqual(
            login_response.json()["error"],
            "Your account is awaiting administrator approval."
        )

    # =====================================================
    # 5. Email validation
    # =====================================================

    def test_duplicate_email_is_rejected(self):
        first_response = self.register()

        self.assertEqual(first_response.status_code, 201)

        second_response = self.register()

        self.assertEqual(second_response.status_code, 400)
        self.assertIn("email", second_response.json())
        self.assertEqual(self.User.objects.count(), 1)

    def test_invalid_email_is_rejected(self):
        data = self.valid_data.copy()
        data["email"] = "not-an-email"

        response = self.register(data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.json())
        self.assertEqual(self.User.objects.count(), 0)

    # =====================================================
    # 6. Required fields
    # =====================================================

    def test_missing_required_fields_are_rejected(self):
        fields = (
            "name",
            "email",
            "password",
            "requested_department",
            "requested_role",
        )

        index = 0

        while index < len(fields):
            field = fields[index]

            with self.subTest(missing_field=field):
                data = self.valid_data.copy()
                del data[field]

                response = self.register(data)

                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())
                self.assertEqual(self.User.objects.count(), 0)

            index += 1

    def test_blank_required_fields_are_rejected(self):
        fields = (
            "name",
            "email",
            "password",
            "requested_department",
            "requested_role",
        )

        index = 0

        while index < len(fields):
            field = fields[index]

            with self.subTest(blank_field=field):
                data = self.valid_data.copy()
                data[field] = ""

                response = self.register(data)

                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json())
                self.assertEqual(self.User.objects.count(), 0)

            index += 1

    # =====================================================
    # 7. Department validation
    # =====================================================

    def test_nonexistent_department_is_rejected(self):
        data = self.valid_data.copy()
        data["requested_department"] = 999999

        response = self.register(data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("requested_department", response.json())
        self.assertEqual(self.User.objects.count(), 0)

    def test_invalid_department_type_is_rejected(self):
        data = self.valid_data.copy()
        data["requested_department"] = "not-an-id"

        response = self.register(data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("requested_department", response.json())
        self.assertEqual(self.User.objects.count(), 0)

    def test_null_department_is_rejected(self):
        data = self.valid_data.copy()
        data["requested_department"] = None

        response = self.register(data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("requested_department", response.json())
        self.assertEqual(self.User.objects.count(), 0)

    # =====================================================
    # 8. Role validation
    # =====================================================

    def test_nonexistent_role_is_rejected(self):
        data = self.valid_data.copy()
        data["requested_role"] = 999999

        response = self.register(data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("requested_role", response.json())
        self.assertEqual(self.User.objects.count(), 0)

    def test_invalid_role_type_is_rejected(self):
        data = self.valid_data.copy()
        data["requested_role"] = "not-an-id"

        response = self.register(data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("requested_role", response.json())
        self.assertEqual(self.User.objects.count(), 0)

    def test_null_role_is_rejected(self):
        data = self.valid_data.copy()
        data["requested_role"] = None

        response = self.register(data)

        self.assertEqual(response.status_code, 400)
        self.assertIn("requested_role", response.json())
        self.assertEqual(self.User.objects.count(), 0)

    # =====================================================
    # 9. Password validation
    # =====================================================

    @override_settings(
        AUTH_PASSWORD_VALIDATORS=[
            {
                "NAME": (
                    "django.contrib.auth.password_validation."
                    "MinimumLengthValidator"
                ),
                "OPTIONS": {"min_length": 8}
            },
            {
                "NAME": (
                    "django.contrib.auth.password_validation."
                    "NumericPasswordValidator"
                )
            },
            {
                "NAME": (
                    "django.contrib.auth.password_validation."
                    "UserAttributeSimilarityValidator"
                )
            }
        ]
    )
    def test_weak_passwords_are_rejected(self):
        weak_passwords = (
            "abc",
            "123456789",
            "sara.new@example.com",
        )

        index = 0

        while index < len(weak_passwords):
            password = weak_passwords[index]

            with self.subTest(password=password):
                data = self.valid_data.copy()
                data["password"] = password

                response = self.register(data)

                self.assertEqual(response.status_code, 400)
                self.assertIn("password", response.json())
                self.assertEqual(self.User.objects.count(), 0)

            index += 1

    # =====================================================
    # 10. CSRF protection
    # =====================================================

    def test_registration_without_csrf_is_rejected(self):
        response = self.register(include_csrf=False)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.User.objects.count(), 0)

    def test_csrf_cookie_without_header_is_rejected(self):
        self.get_csrf_token()

        response = self.register(include_csrf=False)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.User.objects.count(), 0)

    def test_invalid_csrf_token_is_rejected(self):
        self.get_csrf_token()

        response = self.client.post(
            self.register_url,
            data=json.dumps(self.valid_data),
            content_type="application/json",
            HTTP_X_CSRFTOKEN="invalid-token"
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.User.objects.count(), 0)

    # =====================================================
    # 11. HTTP method restrictions
    # =====================================================

    def test_get_registration_is_not_allowed(self):
        response = self.client.get(self.register_url)

        self.assertEqual(response.status_code, 405)
        self.assertEqual(self.User.objects.count(), 0)



class PendingRegistrationsTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.pending_url = "/api/auth/registrations/pending/"

        cls.emergency = Department.objects.create(
            name="Emergency",
            description="Emergency medical services",
        )

        cls.cardiology = Department.objects.create(
            name="Cardiology",
            description="Heart-related medical services",
        )

        cls.nurse_role = Role.objects.get(name="Nurse")

        cls.doctor_role = Role.objects.get(name="Doctor")

        cls.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="Admin123!Test",
            name="Admin"
        )

        cls.nurse = User.objects.create_user(
            email="nurse@example.com",
            password="Nurse123!Test",
            name="Nurse",
            is_active=True,
            approval_status="approved"
        )

        cls.staff_user = User.objects.create_user(
            email="staff@example.com",
            password="Staff123!Test",
            name="Staff Member",
            is_active=True,
            is_staff=True,
            approval_status="approved"
        )

        cls.pending_sara = User.objects.create_user(
            email="sara@example.com",
            password="Sara123!Test",
            name="Sara",
            requested_department=cls.emergency,
            requested_role=cls.nurse_role,
        )

        cls.pending_lina = User.objects.create_user(
            email="lina@example.com",
            password="Lina123!Test",
            name="Lina",
            requested_department=cls.cardiology,
            requested_role=cls.doctor_role,
        )

        cls.rejected_user = User.objects.create_user(
            email="rejected@example.com",
            password="Rejected123!Test",
            name="Rejected User",
            approval_status="rejected"
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    # =====================================================
    # 1. Administrator can access the endpoint
    # =====================================================

    def test_admin_can_list_pending_registrations(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.pending_url)

        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.json(), list)

    # =====================================================
    # 2. Only pending registrations are returned
    # =====================================================

    def test_only_pending_users_are_returned(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.pending_url)

        self.assertEqual(response.status_code, 200)

        data = response.json()
        received_ids = set()

        index = 0
        while index < len(data):
            received_ids.add(data[index]["id"])
            index += 1

        expected_ids = {
            self.pending_sara.id,
            self.pending_lina.id
        }

        self.assertEqual(received_ids, expected_ids)

    # =====================================================
    # 3. Response contains permitted fields
    # =====================================================

    def test_pending_list_excludes_sensitive_fields(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.pending_url)

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(len(data), 2)

        expected_fields = {
            "id",
            "name",
            "email",
            "avatar",
            "date_joined",
            "approval_status",
            "requested_department",
            "requested_department_name",
            "requested_role",
            "requested_role_name",
        }

        index = 0
        while index < len(data):
            self.assertEqual(
                set(data[index].keys()),
                expected_fields
            )

            self.assertEqual(
                data[index]["approval_status"],
                "pending"
            )

            self.assertNotIn("password", data[index])
            self.assertNotIn("is_superuser", data[index])
            self.assertNotIn("is_staff", data[index])

            index += 1

    # =====================================================
    # 4. Requested department and role are returned
    # =====================================================

    def test_pending_users_include_requested_department_and_role(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.pending_url)

        self.assertEqual(response.status_code, 200)

        data = response.json()
        registrations = {}

        index = 0
        while index < len(data):
            registrations[data[index]["id"]] = data[index]
            index += 1

        sara_data = registrations[self.pending_sara.id]

        self.assertEqual(
            sara_data["requested_department"],
            self.emergency.id
        )

        self.assertEqual(
            sara_data["requested_department_name"],
            "Emergency"
        )

        self.assertEqual(
            sara_data["requested_role"],
            self.nurse_role.id
        )

        self.assertEqual(
            sara_data["requested_role_name"],
            "Nurse"
        )

        lina_data = registrations[self.pending_lina.id]

        self.assertEqual(
            lina_data["requested_department"],
            self.cardiology.id
        )

        self.assertEqual(
            lina_data["requested_department_name"],
            "Cardiology"
        )

        self.assertEqual(
            lina_data["requested_role"],
            self.doctor_role.id
        )

        self.assertEqual(
            lina_data["requested_role_name"],
            "Doctor"
        )

    # =====================================================
    # 5. Older registrations with missing choices
    # =====================================================

    def test_pending_user_without_department_or_role(self):
        User = get_user_model()

        old_user = User.objects.create_user(
            email="old@example.com",
            password="OldUser123!Test",
            name="Old Pending User",
        )

        self.client.force_login(self.admin)

        response = self.client.get(self.pending_url)

        self.assertEqual(response.status_code, 200)

        data = response.json()
        old_user_data = None

        index = 0
        while index < len(data):
            if data[index]["id"] == old_user.id:
                old_user_data = data[index]
                break

            index += 1

        self.assertIsNotNone(old_user_data)

        self.assertIsNone(
            old_user_data["requested_department"]
        )

        self.assertIsNone(
            old_user_data["requested_department_name"]
        )

        self.assertIsNone(
            old_user_data["requested_role"]
        )

        self.assertIsNone(
            old_user_data["requested_role_name"]
        )

    # =====================================================
    # 6. Regular users cannot access
    # =====================================================

    def test_regular_user_cannot_list_pending_registrations(self):
        self.client.force_login(self.nurse)

        response = self.client.get(self.pending_url)

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            response.json()["message"],
            "Administrator access required."
        )

    # =====================================================
    # 7. is_staff alone does not grant administrator access
    # =====================================================

    def test_staff_user_without_superuser_cannot_access(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(self.pending_url)

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            response.json()["message"],
            "Administrator access required."
        )

    # =====================================================
    # 8. Unauthenticated users cannot access
    # =====================================================

    def test_unauthenticated_user_cannot_access(self):
        response = self.client.get(self.pending_url)

        self.assertIn(response.status_code, [401, 403])

    # =====================================================
    # 9. Empty pending list returns an empty array
    # =====================================================

    def test_empty_pending_registrations(self):
        User = get_user_model()

        User.objects.filter(
            approval_status="pending"
        ).delete()

        self.client.force_login(self.admin)

        response = self.client.get(self.pending_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])



class ApproveRegistrationTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.emergency = Department.objects.create(
            name="Emergency",
            description="Emergency medical services",
        )

        cls.nurse_role = Role.objects.get(
            name="Nurse"
        )

        cls.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="Admin123!Test",
            name="Admin"
        )

        cls.nurse = User.objects.create_user(
            email="nurse@example.com",
            password="Nurse123!Test",
            name="Nurse",
            approval_status="approved",
            is_active=True
        )

        cls.staff_user = User.objects.create_user(
            email="staff@example.com",
            password="Staff123!Test",
            name="Staff Member",
            approval_status="approved",
            is_active=True,
            is_staff=True
        )

        cls.pending_user = User.objects.create_user(
            email="sara@example.com",
            password="Sara123!Test",
            name="Sara",
            requested_department=cls.emergency,
            requested_role=cls.nurse_role
        )

        cls.approved_user = User.objects.create_user(
            email="approved@example.com",
            password="Approved123!Test",
            name="Approved User",
            approval_status="approved",
            is_active=True
        )

        cls.rejected_user = User.objects.create_user(
            email="rejected@example.com",
            password="Rejected123!Test",
            name="Rejected User",
            approval_status="rejected",
            is_active=False
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    # =====================================================
    # Helpers
    # =====================================================

    def approval_url(self, user_id):
        return f"/api/auth/registrations/{user_id}/approve/"

    def get_csrf_token(self):
        response = self.client.get("/api/auth/csrf/")
        self.assertEqual(response.status_code, 200)
        return response.json()["csrf_token"]

    def approve(self, user_id, include_csrf=True):
        headers = {}

        if include_csrf:
            headers["HTTP_X_CSRFTOKEN"] = self.get_csrf_token()

        return self.client.post(
            self.approval_url(user_id),
            **headers
        )

    # =====================================================
    # 1. Successful approval
    # =====================================================

    def test_admin_can_approve_pending_registration(self):
        self.client.force_login(self.admin)

        response = self.approve(self.pending_user.id)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["message"],
            "Registration approved successfully."
        )

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "approved"
        )
        self.assertTrue(self.pending_user.is_active)

        self.assertFalse(self.pending_user.is_staff)
        self.assertFalse(self.pending_user.is_superuser)

    def test_repeated_approval_preserves_single_membership(self):
        self.client.force_login(self.admin)

        first_response = self.approve(self.pending_user.id)
        second_response = self.approve(self.pending_user.id)

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 409)
        self.assertEqual(
            DepartmentMembership.objects.filter(user=self.pending_user).count(),
            1,
        )

    # =====================================================
    # 2. Approval creates the correct membership
    # =====================================================

    def test_approval_creates_department_membership(self):
        self.client.force_login(self.admin)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

        response = self.approve(self.pending_user.id)

        self.assertEqual(response.status_code, 200)

        memberships = DepartmentMembership.objects.filter(
            user=self.pending_user
        )

        self.assertEqual(memberships.count(), 1)

        membership = memberships.get()

        self.assertEqual(
            membership.department,
            self.emergency
        )

        self.assertEqual(
            membership.role,
            self.nurse_role
        )

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.requested_department,
            self.emergency
        )

        self.assertEqual(
            self.pending_user.requested_role,
            self.nurse_role
        )

    # =====================================================
    # 3. Approved user can log in
    # =====================================================

    def test_approved_user_can_login_after_approval(self):
        self.client.force_login(self.admin)

        response = self.approve(self.pending_user.id)
        self.assertEqual(response.status_code, 200)

        self.client.logout()

        login_response = self.client.post(
            "/api/auth/login/",
            data=json.dumps({
                "email": "sara@example.com",
                "password": "Sara123!Test"
            }),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.get_csrf_token()
        )

        self.assertEqual(login_response.status_code, 200)

    # =====================================================
    # 4. Regular user cannot approve
    # =====================================================

    def test_regular_user_cannot_approve(self):
        self.client.force_login(self.nurse)

        response = self.approve(self.pending_user.id)

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            response.json()["message"],
            "Administrator access required."
        )

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )
        self.assertFalse(self.pending_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 5. is_staff alone is not enough
    # =====================================================

    def test_staff_user_cannot_approve(self):
        self.client.force_login(self.staff_user)

        response = self.approve(self.pending_user.id)

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 6. Unauthenticated users cannot approve
    # =====================================================

    def test_unauthenticated_user_cannot_approve(self):
        response = self.approve(self.pending_user.id)

        self.assertIn(response.status_code, [401, 403])

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )
        self.assertFalse(self.pending_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 7. Nonexistent user returns 404
    # =====================================================

    def test_approve_nonexistent_user(self):
        self.client.force_login(self.admin)

        response = self.approve(999999)

        self.assertEqual(response.status_code, 404)

    # =====================================================
    # 8. Already approved user returns 409
    # =====================================================

    def test_cannot_approve_already_approved_user(self):
        self.client.force_login(self.admin)

        response = self.approve(self.approved_user.id)

        self.assertEqual(response.status_code, 409)

        self.assertEqual(
            response.json()["message"],
            "Only pending registrations can be approved."
        )

        self.approved_user.refresh_from_db()

        self.assertEqual(
            self.approved_user.approval_status,
            "approved"
        )

    # =====================================================
    # 9. Rejected user cannot be approved
    # =====================================================

    def test_cannot_approve_rejected_user(self):
        self.client.force_login(self.admin)

        response = self.approve(self.rejected_user.id)

        self.assertEqual(response.status_code, 409)

        self.rejected_user.refresh_from_db()

        self.assertEqual(
            self.rejected_user.approval_status,
            "rejected"
        )
        self.assertFalse(self.rejected_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.rejected_user
            ).exists()
        )

    # =====================================================
    # 10. Approving twice returns 409
    # =====================================================

    def test_cannot_approve_same_user_twice(self):
        self.client.force_login(self.admin)

        first_response = self.approve(self.pending_user.id)
        second_response = self.approve(self.pending_user.id)

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 409)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "approved"
        )
        self.assertTrue(self.pending_user.is_active)

        self.assertEqual(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).count(),
            1
        )

    # =====================================================
    # 11. Missing requested department
    # =====================================================

    def test_cannot_approve_without_requested_department(self):
        self.pending_user.requested_department = None
        self.pending_user.save(
            update_fields=["requested_department"]
        )

        self.client.force_login(self.admin)

        response = self.approve(self.pending_user.id)

        self.assertEqual(response.status_code, 400)

        self.assertEqual(
            response.json()["message"],
            (
                "Registration must have a requested "
                "department and role before approval."
            )
        )

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )
        self.assertFalse(self.pending_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 12. Missing requested role
    # =====================================================

    def test_cannot_approve_without_requested_role(self):
        self.pending_user.requested_role = None
        self.pending_user.save(
            update_fields=["requested_role"]
        )

        self.client.force_login(self.admin)

        response = self.approve(self.pending_user.id)

        self.assertEqual(response.status_code, 400)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )
        self.assertFalse(self.pending_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 13. Existing membership prevents approval
    # =====================================================

    def test_cannot_approve_user_with_existing_membership(self):
        DepartmentMembership.objects.create(
            user=self.pending_user,
            department=self.emergency,
            role=self.nurse_role
        )

        self.client.force_login(self.admin)

        response = self.approve(self.pending_user.id)

        self.assertEqual(response.status_code, 409)

        self.assertEqual(
            response.json()["message"],
            "This user already has a department membership."
        )

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )
        self.assertFalse(self.pending_user.is_active)

        self.assertEqual(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).count(),
            1
        )

    # =====================================================
    # 14. Transaction rollback on save failure
    # =====================================================

    def test_approval_rolls_back_if_user_save_fails(self):
        self.client.force_login(self.admin)

        with patch(
            "accounts.views.User.save",
            side_effect=RuntimeError("Simulated save failure")
        ):
            with self.assertRaisesMessage(
                RuntimeError,
                "Simulated save failure"
            ):
                self.approve(self.pending_user.id)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )
        self.assertFalse(self.pending_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 15. Missing CSRF token returns 403
    # =====================================================

    def test_approval_requires_csrf(self):
        self.client.force_login(self.admin)
        self.get_csrf_token()

        response = self.approve(
            self.pending_user.id,
            include_csrf=False
        )

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 16. Invalid CSRF token returns 403
    # =====================================================

    def test_invalid_csrf_token_is_rejected(self):
        self.client.force_login(self.admin)
        self.get_csrf_token()

        response = self.client.post(
            self.approval_url(self.pending_user.id),
            HTTP_X_CSRFTOKEN="invalid-token"
        )

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 17. GET requests are not allowed
    # =====================================================

    def test_get_request_is_not_allowed(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            self.approval_url(self.pending_user.id)
        )

        self.assertEqual(response.status_code, 405)

class DepartmentScopedApprovalTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        # Departments
        cls.emergency = Department.objects.create(
            name="Emergency"
        )

        cls.cardiology = Department.objects.create(
            name="Cardiology"
        )

        # Predefined roles
        cls.administrator_role = Role.objects.get(
            name="Administrator"
        )

        cls.nurse_role = Role.objects.get(
            name="Nurse"
        )

        # Emergency administrator
        cls.emergency_admin = User.objects.create_user(
            email="emergency.admin@example.com",
            password="StrongTestPassword123!",
            name="Emergency Administrator",
            approval_status="approved",
            is_active=True,
        )

        # Cardiology administrator
        cls.cardiology_admin = User.objects.create_user(
            email="cardiology.admin@example.com",
            password="StrongTestPassword123!",
            name="Cardiology Administrator",
            approval_status="approved",
            is_active=True,
        )

        # Regular nurse
        cls.nurse = User.objects.create_user(
            email="nurse@example.com",
            password="StrongTestPassword123!",
            name="Emergency Nurse",
            approval_status="approved",
            is_active=True,
        )

        # Django staff user without Administrator role
        cls.staff_user = User.objects.create_user(
            email="staff@example.com",
            password="StrongTestPassword123!",
            name="Django Staff Member",
            approval_status="approved",
            is_active=True,
            is_staff=True,
        )

        # Pending department administrator
        cls.pending_admin = User.objects.create_user(
            email="pending.admin@example.com",
            password="StrongTestPassword123!",
            name="Pending Administrator",
            approval_status="pending",
            is_active=True,
        )

        # System superuser
        cls.superuser = User.objects.create_superuser(
            email="superuser@example.com",
            password="StrongTestPassword123!",
            name="System Administrator",
        )

        # Department administrator memberships
        DepartmentMembership.objects.create(
            user=cls.emergency_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=cls.cardiology_admin,
            department=cls.cardiology,
            role=cls.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=cls.pending_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

        # Regular nurse membership
        DepartmentMembership.objects.create(
            user=cls.nurse,
            department=cls.emergency,
            role=cls.nurse_role,
        )

        # Emergency registration
        cls.pending_emergency = User.objects.create_user(
            email="applicant.emergency@example.com",
            password="StrongTestPassword123!",
            name="Emergency Applicant",
            requested_department=cls.emergency,
            requested_role=cls.nurse_role,
        )

        # Cardiology registration
        cls.pending_cardiology = User.objects.create_user(
            email="applicant.cardiology@example.com",
            password="StrongTestPassword123!",
            name="Cardiology Applicant",
            requested_department=cls.cardiology,
            requested_role=cls.nurse_role,
        )

        # Registration requesting Administrator privileges
        cls.pending_administrator_role = User.objects.create_user(
            email="applicant.admin@example.com",
            password="StrongTestPassword123!",
            name="Administrator Applicant",
            requested_department=cls.emergency,
            requested_role=cls.administrator_role,
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    # =====================================================
    # Helpers
    # =====================================================

    def approval_url(self, user_id):
        return f"/api/auth/registrations/{user_id}/approve/"

    def get_csrf_token(self):
        response = self.client.get("/api/auth/csrf/")

        self.assertEqual(response.status_code, 200)

        return response.json()["csrf_token"]

    def approve_as(self, actor, applicant):
        self.client.force_login(actor)

        token = self.get_csrf_token()

        return self.client.post(
            self.approval_url(applicant.id),
            HTTP_X_CSRFTOKEN=token,
        )

    def assert_registration_unchanged(self, applicant):
        applicant.refresh_from_db()

        self.assertEqual(
            applicant.approval_status,
            "pending",
        )

        self.assertFalse(applicant.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=applicant
            ).exists()
        )

    # =====================================================
    # Department administrator approval
    # =====================================================

    def test_admin_can_approve_own_department(self):
        response = self.approve_as(
            self.emergency_admin,
            self.pending_emergency,
        )

        self.assertEqual(response.status_code, 200)

        self.pending_emergency.refresh_from_db()

        self.assertEqual(
            self.pending_emergency.approval_status,
            "approved",
        )

        self.assertTrue(self.pending_emergency.is_active)

        membership = DepartmentMembership.objects.get(
            user=self.pending_emergency
        )

        self.assertEqual(
            membership.department,
            self.emergency,
        )

        self.assertEqual(
            membership.role,
            self.nurse_role,
        )

    def test_admin_cannot_approve_other_department(self):
        response = self.approve_as(
            self.emergency_admin,
            self.pending_cardiology,
        )

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            response.json()["message"],
            "You cannot approve registrations for this department.",
        )

        self.assert_registration_unchanged(
            self.pending_cardiology
        )

    def test_admin_can_approve_multiple_managed_departments(self):
        DepartmentMembership.objects.create(
            user=self.emergency_admin,
            department=self.cardiology,
            role=self.administrator_role,
        )

        response = self.approve_as(
            self.emergency_admin,
            self.pending_cardiology,
        )

        self.assertEqual(response.status_code, 200)

        self.pending_cardiology.refresh_from_db()

        self.assertEqual(
            self.pending_cardiology.approval_status,
            "approved",
        )

        self.assertTrue(self.pending_cardiology.is_active)

        self.assertTrue(
            DepartmentMembership.objects.filter(
                user=self.pending_cardiology,
                department=self.cardiology,
                role=self.nurse_role,
            ).exists()
        )

    def test_department_admin_does_not_require_is_staff(self):
        self.assertFalse(self.emergency_admin.is_staff)
        self.assertFalse(self.emergency_admin.is_superuser)

        response = self.approve_as(
            self.emergency_admin,
            self.pending_emergency,
        )

        self.assertEqual(response.status_code, 200)

    # =====================================================
    # System superuser
    # =====================================================

    def test_superuser_can_approve_any_department(self):
        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.superuser
            ).exists()
        )

        response = self.approve_as(
            self.superuser,
            self.pending_cardiology,
        )

        self.assertEqual(response.status_code, 200)

        self.pending_cardiology.refresh_from_db()

        self.assertEqual(
            self.pending_cardiology.approval_status,
            "approved",
        )

        self.assertTrue(self.pending_cardiology.is_active)

    # =====================================================
    # Unauthorized users
    # =====================================================

    def test_regular_nurse_cannot_approve(self):
        response = self.approve_as(
            self.nurse,
            self.pending_emergency,
        )

        self.assertEqual(response.status_code, 403)

        self.assert_registration_unchanged(
            self.pending_emergency
        )

    def test_is_staff_alone_cannot_approve(self):
        response = self.approve_as(
            self.staff_user,
            self.pending_emergency,
        )

        self.assertEqual(response.status_code, 403)

        self.assert_registration_unchanged(
            self.pending_emergency
        )

    def test_pending_department_admin_cannot_approve(self):
        response = self.approve_as(
            self.pending_admin,
            self.pending_emergency,
        )

        self.assertIn(response.status_code, [401, 403])

        self.assert_registration_unchanged(
            self.pending_emergency
        )

    # =====================================================
    # Administrator role protection
    # =====================================================

    def test_department_admin_cannot_approve_administrator_role(self):
        response = self.approve_as(
            self.emergency_admin,
            self.pending_administrator_role,
        )

        self.assertEqual(response.status_code, 403)

        self.assert_registration_unchanged(
            self.pending_administrator_role
        )

    def test_superuser_cannot_approve_administrator_role(self):
        response = self.approve_as(
            self.superuser,
            self.pending_administrator_role,
        )

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            response.json()["message"],
            (
                "Only Nurse or Doctor registrations can be approved."
            ),
        )

        self.assert_registration_unchanged(
            self.pending_administrator_role
        )

class RejectRegistrationTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.emergency = Department.objects.create(
            name="Emergency",
            description="Emergency medical services",
        )

        cls.nurse_role = Role.objects.get(
            name="Nurse",)

        cls.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="Admin123!Test",
            name="Admin"
        )

        cls.nurse = User.objects.create_user(
            email="nurse@example.com",
            password="Nurse123!Test",
            name="Nurse",
            approval_status="approved",
            is_active=True
        )

        cls.staff_user = User.objects.create_user(
            email="staff@example.com",
            password="Staff123!Test",
            name="Staff",
            approval_status="approved",
            is_active=True,
            is_staff=True
        )

        cls.pending_user = User.objects.create_user(
            email="pending@example.com",
            password="Pending123!Test",
            name="Pending User",
            requested_department=cls.emergency,
            requested_role=cls.nurse_role
        )

        cls.approved_user = User.objects.create_user(
            email="approved@example.com",
            password="Approved123!Test",
            name="Approved User",
            approval_status="approved",
            is_active=True
        )

        cls.rejected_user = User.objects.create_user(
            email="rejected@example.com",
            password="Rejected123!Test",
            name="Rejected User",
            approval_status="rejected",
            is_active=False
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    # =====================================================
    # Helpers
    # =====================================================

    def rejection_url(self, user_id):
        return f"/api/auth/registrations/{user_id}/reject/"

    def get_csrf_token(self):
        response = self.client.get("/api/auth/csrf/")

        self.assertEqual(response.status_code, 200)

        return response.json()["csrf_token"]

    def reject(self, user_id, include_csrf=True):
        headers = {}

        if include_csrf:
            headers["HTTP_X_CSRFTOKEN"] = self.get_csrf_token()

        return self.client.post(
            self.rejection_url(user_id),
            **headers
        )

    # =====================================================
    # 1. Successful rejection
    # =====================================================

    def test_admin_can_reject_pending_registration(self):
        self.client.force_login(self.admin)

        response = self.reject(self.pending_user.id)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["message"],
            "Registration rejected successfully."
        )

        self.assertEqual(
            response.json()["id"],
            self.pending_user.id
        )

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "rejected"
        )

        self.assertFalse(self.pending_user.is_active)

    # =====================================================
    # 2. Rejection preserves requested department and role
    # =====================================================

    def test_rejection_preserves_requested_department_and_role(self):
        self.client.force_login(self.admin)

        response = self.reject(self.pending_user.id)

        self.assertEqual(response.status_code, 200)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.requested_department,
            self.emergency
        )

        self.assertEqual(
            self.pending_user.requested_role,
            self.nurse_role
        )

        self.assertEqual(
            self.pending_user.approval_status,
            "rejected"
        )

        self.assertFalse(self.pending_user.is_active)

    # =====================================================
    # 3. Rejection does not create a membership
    # =====================================================

    def test_rejection_does_not_create_department_membership(self):
        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

        self.client.force_login(self.admin)

        response = self.reject(self.pending_user.id)

        self.assertEqual(response.status_code, 200)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "rejected"
        )

        self.assertFalse(self.pending_user.is_active)

    # =====================================================
    # 4. Older registrations can still be rejected
    # =====================================================

    def test_reject_pending_user_without_department_or_role(self):
        User = get_user_model()

        old_user = User.objects.create_user(
            email="old@example.com",
            password="OldUser123!Test",
            name="Old Pending User"
        )

        self.assertIsNone(old_user.requested_department)
        self.assertIsNone(old_user.requested_role)

        self.client.force_login(self.admin)

        response = self.reject(old_user.id)

        self.assertEqual(response.status_code, 200)

        old_user.refresh_from_db()

        self.assertEqual(
            old_user.approval_status,
            "rejected"
        )

        self.assertFalse(old_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=old_user
            ).exists()
        )

    # =====================================================
    # 5. Rejected user cannot log in
    # =====================================================

    def test_rejected_user_cannot_login_after_rejection(self):
        self.client.force_login(self.admin)

        response = self.reject(self.pending_user.id)

        self.assertEqual(response.status_code, 200)

        self.client.logout()

        login_response = self.client.post(
            "/api/auth/login/",
            data=json.dumps({
                "email": "pending@example.com",
                "password": "Pending123!Test"
            }),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.get_csrf_token()
        )

        self.assertEqual(login_response.status_code, 403)

        self.assertEqual(
            login_response.json()["error"],
            "Your registration request was rejected."
        )

    # =====================================================
    # 6. Regular users cannot reject registrations
    # =====================================================

    def test_regular_user_cannot_reject(self):
        self.client.force_login(self.nurse)

        response = self.reject(self.pending_user.id)

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            response.json()["message"],
            "Administrator access required."
        )

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )

        self.assertFalse(self.pending_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 7. is_staff does not grant administrator privileges
    # =====================================================

    def test_staff_user_cannot_reject(self):
        self.client.force_login(self.staff_user)

        response = self.reject(self.pending_user.id)

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 8. Unauthenticated users cannot reject
    # =====================================================

    def test_unauthenticated_user_cannot_reject(self):
        response = self.reject(self.pending_user.id)

        self.assertIn(response.status_code, [401, 403])

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )

        self.assertFalse(self.pending_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 9. Nonexistent user returns 404
    # =====================================================

    def test_reject_nonexistent_user(self):
        self.client.force_login(self.admin)

        response = self.reject(999999)

        self.assertEqual(response.status_code, 404)

    # =====================================================
    # 10. Approved registration cannot be rejected
    # =====================================================

    def test_cannot_reject_approved_user(self):
        self.client.force_login(self.admin)

        response = self.reject(self.approved_user.id)

        self.assertEqual(response.status_code, 409)

        self.assertEqual(
            response.json()["message"],
            "Only pending registrations can be rejected."
        )

        self.approved_user.refresh_from_db()

        self.assertEqual(
            self.approved_user.approval_status,
            "approved"
        )

        self.assertTrue(self.approved_user.is_active)

    # =====================================================
    # 11. Already rejected registration returns 409
    # =====================================================

    def test_cannot_reject_already_rejected_user(self):
        self.client.force_login(self.admin)

        response = self.reject(self.rejected_user.id)

        self.assertEqual(response.status_code, 409)

        self.rejected_user.refresh_from_db()

        self.assertEqual(
            self.rejected_user.approval_status,
            "rejected"
        )

        self.assertFalse(self.rejected_user.is_active)

    # =====================================================
    # 12. Rejecting the same account twice
    # =====================================================

    def test_cannot_reject_same_user_twice(self):
        self.client.force_login(self.admin)

        first_response = self.reject(self.pending_user.id)
        second_response = self.reject(self.pending_user.id)

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 409)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "rejected"
        )

        self.assertFalse(self.pending_user.is_active)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 13. CSRF token is required
    # =====================================================

    def test_rejection_requires_csrf(self):
        self.client.force_login(self.admin)
        self.get_csrf_token()

        response = self.reject(
            self.pending_user.id,
            include_csrf=False
        )

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 14. Invalid CSRF token is rejected
    # =====================================================

    def test_invalid_csrf_token_is_rejected(self):
        self.client.force_login(self.admin)
        self.get_csrf_token()

        response = self.client.post(
            self.rejection_url(self.pending_user.id),
            HTTP_X_CSRFTOKEN="invalid-token"
        )

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.pending_user
            ).exists()
        )

    # =====================================================
    # 15. GET requests are not allowed
    # =====================================================

    def test_get_request_is_not_allowed(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            self.rejection_url(self.pending_user.id)
        )

        self.assertEqual(response.status_code, 405)

    # =====================================================
    # 16. Rejected users disappear from pending list
    # =====================================================

    def test_rejected_user_removed_from_pending_list(self):
        self.client.force_login(self.admin)

        rejection_response = self.reject(self.pending_user.id)

        self.assertEqual(rejection_response.status_code, 200)

        list_response = self.client.get(
            "/api/auth/registrations/pending/"
        )

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.json(), [])

class DepartmentScopedRejectionTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        # Departments
        cls.emergency = Department.objects.create(
            name="Emergency"
        )

        cls.cardiology = Department.objects.create(
            name="Cardiology"
        )

        # Roles already created by migration 0007
        cls.nurse_role = Role.objects.get(
            name="Nurse"
        )

        cls.administrator_role = Role.objects.get(
            name="Administrator"
        )

        # System superuser
        cls.superuser = User.objects.create_superuser(
            email="superuser@example.com",
            name="System Administrator",
            password="StrongTestPassword123!",
            approval_status="approved",
        )

        # Emergency administrator
        cls.emergency_admin = User.objects.create_user(
            email="emergency.admin@example.com",
            name="Emergency Administrator",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        DepartmentMembership.objects.create(
            user=cls.emergency_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

        # Regular nurse
        cls.nurse = User.objects.create_user(
            email="nurse@example.com",
            name="Regular Nurse",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        DepartmentMembership.objects.create(
            user=cls.nurse,
            department=cls.emergency,
            role=cls.nurse_role,
        )

        # User with is_staff=True but no Administrator role
        cls.staff_user = User.objects.create_user(
            email="staff@example.com",
            name="Django Staff User",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
            is_staff=True,
        )

        # Pending department administrator
        cls.pending_admin = User.objects.create_user(
            email="pending.admin@example.com",
            name="Pending Administrator",
            password="StrongTestPassword123!",
            approval_status="pending",
            is_active=True,
        )

        DepartmentMembership.objects.create(
            user=cls.pending_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

        # Applicant requesting Emergency
        cls.emergency_applicant = User.objects.create_user(
            email="emergency.applicant@example.com",
            name="Emergency Applicant",
            password="StrongTestPassword123!",
            approval_status="pending",
            is_active=False,
            requested_department=cls.emergency,
            requested_role=cls.nurse_role,
        )

        # Applicant requesting Cardiology
        cls.cardiology_applicant = User.objects.create_user(
            email="cardiology.applicant@example.com",
            name="Cardiology Applicant",
            password="StrongTestPassword123!",
            approval_status="pending",
            is_active=False,
            requested_department=cls.cardiology,
            requested_role=cls.nurse_role,
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    def reject_as(self, administrator, applicant):
        self.client.force_login(administrator)

        self.client.get("/api/auth/csrf/")

        csrf_token = self.client.cookies["csrftoken"].value

        return self.client.post(
            reverse(
                "reject-registration",
                kwargs={"user_id": applicant.id}
            ),
            HTTP_X_CSRFTOKEN=csrf_token,
        )

    def assert_still_pending(self, applicant):
        applicant.refresh_from_db()

        self.assertEqual(
            applicant.approval_status,
            "pending"
        )

        self.assertFalse(applicant.is_active)

    # =====================================================
    # 1. Administrator can reject own department
    # =====================================================

    def test_admin_can_reject_own_department(self):
        response = self.reject_as(
            self.emergency_admin,
            self.emergency_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.emergency_applicant.refresh_from_db()

        self.assertEqual(
            self.emergency_applicant.approval_status,
            "rejected"
        )

        self.assertFalse(
            self.emergency_applicant.is_active
        )

    # =====================================================
    # 2. Administrator cannot reject another department
    # =====================================================

    def test_admin_cannot_reject_other_department(self):
        response = self.reject_as(
            self.emergency_admin,
            self.cardiology_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN
        )

        self.assert_still_pending(
            self.cardiology_applicant
        )

    # =====================================================
    # 3. Administrator can manage multiple departments
    # =====================================================

    def test_admin_can_reject_multiple_managed_departments(self):
        DepartmentMembership.objects.create(
            user=self.emergency_admin,
            department=self.cardiology,
            role=self.administrator_role,
        )

        response = self.reject_as(
            self.emergency_admin,
            self.cardiology_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.cardiology_applicant.refresh_from_db()

        self.assertEqual(
            self.cardiology_applicant.approval_status,
            "rejected"
        )

    # =====================================================
    # 4. Superuser can reject any department
    # =====================================================

    def test_superuser_can_reject_any_department(self):
        response = self.reject_as(
            self.superuser,
            self.cardiology_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.cardiology_applicant.refresh_from_db()

        self.assertEqual(
            self.cardiology_applicant.approval_status,
            "rejected"
        )

    # =====================================================
    # 5. Regular nurse cannot reject registrations
    # =====================================================

    def test_regular_nurse_cannot_reject(self):
        response = self.reject_as(
            self.nurse,
            self.emergency_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN
        )

        self.assert_still_pending(
            self.emergency_applicant
        )

    # =====================================================
    # 6. is_staff alone does not grant permission
    # =====================================================

    def test_is_staff_alone_cannot_reject(self):
        response = self.reject_as(
            self.staff_user,
            self.emergency_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN
        )

        self.assert_still_pending(
            self.emergency_applicant
        )

    # =====================================================
    # 7. Pending administrator cannot reject
    # =====================================================

    def test_pending_department_admin_cannot_reject(self):
        response = self.reject_as(
            self.pending_admin,
            self.emergency_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN
        )

        self.assert_still_pending(
            self.emergency_applicant
        )

    # =====================================================
    # 8. Administrator cannot reject applicant
    #    without a requested department
    # =====================================================

    def test_admin_cannot_reject_without_requested_department(self):
        self.emergency_applicant.requested_department = None

        self.emergency_applicant.save(
            update_fields=["requested_department"]
        )

        response = self.reject_as(
            self.emergency_admin,
            self.emergency_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN
        )

        self.assert_still_pending(
            self.emergency_applicant
        )

    # =====================================================
    # 9. Only pending registrations can be rejected
    # =====================================================

    def test_admin_cannot_reject_already_approved_user(self):
        self.emergency_applicant.approval_status = "approved"
        self.emergency_applicant.is_active = True

        self.emergency_applicant.save(
            update_fields=["approval_status", "is_active"]
        )

        response = self.reject_as(
            self.emergency_admin,
            self.emergency_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_409_CONFLICT
        )

        self.emergency_applicant.refresh_from_db()

        self.assertEqual(
            self.emergency_applicant.approval_status,
            "approved"
        )

        self.assertTrue(
            self.emergency_applicant.is_active
        )

    # =====================================================
    # 10. Rejection must not create department membership
    # =====================================================

    def test_rejection_does_not_create_membership(self):
        response = self.reject_as(
            self.emergency_admin,
            self.emergency_applicant
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.emergency_applicant
            ).exists()
        )

class ApprovedUserPermissionTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="Admin123!Test",
            name="Admin"
        )

        cls.nurse = User.objects.create_user(
            email="nurse@example.com",
            password="Nurse123!Test",
            name="Sara",
            is_active=True,
            approval_status="approved"
        )

        cls.pending_user = User.objects.create_user(
            email="pending@example.com",
            password="Pending123!Test",
            name="Pending User"
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

        self.me_url = "/api/auth/me/"
        self.logout_url = "/api/auth/logout/"
        self.pending_url = "/api/auth/registrations/pending/"

        self.approve_url = (
            f"/api/auth/registrations/{self.pending_user.id}/approve/"
        )

        self.reject_url = (
            f"/api/auth/registrations/{self.pending_user.id}/reject/"
        )

    def get_csrf_token(self):
        response = self.client.get("/api/auth/csrf/")
        self.assertEqual(response.status_code, 200)
        return response.json()["csrf_token"]

    def protected_post(self, url):
        token = self.get_csrf_token()

        return self.client.post(
            url,
            HTTP_X_CSRFTOKEN=token
        )

    # 1. Approved users can access their profile

    def test_approved_user_can_access_me(self):
        self.client.force_login(self.nurse)

        response = self.client.get(self.me_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["id"],
            self.nurse.id
        )

    # 2. Anonymous users cannot access their profile

    def test_anonymous_user_cannot_access_me(self):
        response = self.client.get(self.me_url)

        self.assertIn(response.status_code, [401, 403])

    # 3. Pending approval blocks an existing session

    def test_pending_user_with_existing_session_is_denied(self):
        self.client.force_login(self.nurse)

        first_response = self.client.get(self.me_url)
        self.assertEqual(first_response.status_code, 200)

        self.nurse.approval_status = "pending"
        self.nurse.save(update_fields=["approval_status"])

        second_response = self.client.get(self.me_url)

        self.assertEqual(second_response.status_code, 403)

    # 4. Rejected approval blocks an existing session

    def test_rejected_user_with_existing_session_is_denied(self):
        self.client.force_login(self.nurse)

        first_response = self.client.get(self.me_url)
        self.assertEqual(first_response.status_code, 200)

        self.nurse.approval_status = "rejected"
        self.nurse.save(update_fields=["approval_status"])

        second_response = self.client.get(self.me_url)

        self.assertEqual(second_response.status_code, 403)

    # 5. Disabled accounts lose access

    def test_inactive_user_with_existing_session_is_denied(self):
        self.client.force_login(self.nurse)

        first_response = self.client.get(self.me_url)
        self.assertEqual(first_response.status_code, 200)

        self.nurse.is_active = False
        self.nurse.save(update_fields=["is_active"])

        second_response = self.client.get(self.me_url)

        self.assertIn(second_response.status_code, [401, 403])

    # 6. Revoked superusers cannot list registrations

    def test_revoked_admin_cannot_list_pending_registrations(self):
        self.client.force_login(self.admin)

        first_response = self.client.get(self.pending_url)
        self.assertEqual(first_response.status_code, 200)

        self.admin.approval_status = "rejected"
        self.admin.save(update_fields=["approval_status"])

        second_response = self.client.get(self.pending_url)

        self.assertEqual(second_response.status_code, 403)

    # 7. Revoked superusers cannot approve accounts

    def test_revoked_admin_cannot_approve_registration(self):
        self.client.force_login(self.admin)

        self.admin.approval_status = "rejected"
        self.admin.save(update_fields=["approval_status"])

        response = self.protected_post(self.approve_url)

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )
        self.assertFalse(self.pending_user.is_active)

    # 8. Revoked superusers cannot reject accounts

    def test_revoked_admin_cannot_reject_registration(self):
        self.client.force_login(self.admin)

        self.admin.approval_status = "rejected"
        self.admin.save(update_fields=["approval_status"])

        response = self.protected_post(self.reject_url)

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()

        self.assertEqual(
            self.pending_user.approval_status,
            "pending"
        )
        self.assertFalse(self.pending_user.is_active)

    # 9. Inactive superusers cannot access admin endpoints

    def test_inactive_admin_cannot_access_pending_registrations(self):
        self.client.force_login(self.admin)

        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])

        response = self.client.get(self.pending_url)

        self.assertIn(response.status_code, [401, 403])

    # 10. Revoked users can still log out

    def test_revoked_user_can_still_logout(self):
        self.client.force_login(self.nurse)

        self.nurse.approval_status = "rejected"
        self.nurse.save(update_fields=["approval_status"])

        response = self.protected_post(self.logout_url)

        self.assertEqual(response.status_code, 200)

        me_response = self.client.get(self.me_url)

        self.assertIn(me_response.status_code, [401, 403])

class UserProfileTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        self.owner = User.objects.create_user(
            email="owner@example.com",
            name="Profile Owner",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.url = "/api/auth/me/"

    def test_approved_user_can_get_own_profile(self):
        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.owner.id)
        self.assertEqual(response.data["name"], self.owner.name)
        self.assertEqual(response.data["email"], self.owner.email)
        self.assertNotIn("status", response.data)
        self.assertIn("avatar", response.data)
        self.assertIn("date_joined", response.data)
        self.assertNotIn("phone_number", response.data)
        self.assertNotIn("show_phone_number", response.data)

    def test_unauthenticated_user_cannot_get_profile(self):
        response = self.client.get(self.url)

        self.assertIn(response.status_code, [401, 403])

    def test_pending_user_cannot_get_profile(self):
        self.owner.approval_status = "pending"
        self.owner.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_rejected_user_cannot_get_profile(self):
        self.owner.approval_status = "rejected"
        self.owner.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_inactive_user_cannot_get_profile(self):
        self.owner.is_active = False
        self.owner.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)


class UpdateProfileTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        self.user = User.objects.create_user(
            email="owner@example.com",
            name="Original Name",
            password="StrongTestPassword123!",
            avatar="https://example.com/old.png",
            approval_status="approved",
            is_active=True,
        )

        self.url = "/api/auth/me/"

    def test_user_can_update_multiple_fields(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {
                "name": "Updated Name",
                "avatar": "https://example.com/new.png",
                "phone_number": "+212698765432",
                "show_phone_number": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertEqual(self.user.name, "Updated Name")
        self.assertEqual(
            self.user.avatar,
            "https://example.com/new.png",
        )
        self.assertEqual(response.data["name"], "Updated Name")
        self.assertEqual(response.data["avatar"], "https://example.com/new.png")
        self.assertNotIn("phone_number", response.data)
        self.assertNotIn("show_phone_number", response.data)

        with connection.cursor() as cursor:
            columns = {
                column.name
                for column in connection.introspection.get_table_description(
                    cursor, self.user._meta.db_table
                )
            }
        self.assertNotIn("phone_number", columns)
        self.assertNotIn("show_phone_number", columns)

    def test_partial_update_preserves_other_fields(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {"name": "New Name"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertEqual(self.user.name, "New Name")
        self.assertEqual(
            self.user.avatar,
            "https://example.com/old.png",
        )

    def test_empty_name_is_rejected(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {"name": ""},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)

        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Original Name")

    def test_user_cannot_modify_protected_fields(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {
                "approval_status": "rejected",
                "is_active": False,
                "is_staff": True,
                "is_superuser": True,
                "status": "online",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertEqual(self.user.approval_status, "approved")
        self.assertTrue(self.user.is_active)
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)
        self.assertNotIn("status", response.data)

    def test_user_can_only_update_own_profile(self):
        User = get_user_model()

        other_user = User.objects.create_user(
            email="other@example.com",
            name="Other User",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {
                "name": "Changed Name",
                "id": other_user.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()
        other_user.refresh_from_db()

        self.assertEqual(self.user.name, "Changed Name")
        self.assertEqual(other_user.name, "Other User")

    def test_unauthenticated_user_cannot_update_profile(self):
        response = self.client.patch(
            self.url,
            {"name": "Unauthorized Change"},
            format="json",
        )

        self.assertIn(response.status_code, [401, 403])

        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Original Name")

    def test_pending_user_cannot_update_profile(self):
        self.user.approval_status = "pending"
        self.user.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {"name": "Unauthorized Change"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Original Name")

    def test_rejected_user_cannot_update_profile(self):
        self.user.approval_status = "rejected"
        self.user.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {"name": "Unauthorized Change"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Original Name")

    def test_inactive_user_cannot_update_profile(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {"name": "Unauthorized Change"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Original Name")

    def test_patch_without_csrf_token_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)

        response = client.patch(
            self.url,
            {"name": "Unauthorized Change"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.user.refresh_from_db()
        self.assertEqual(self.user.name, "Original Name")

    def test_patch_with_valid_csrf_token_succeeds(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.user)

        client.get("/api/auth/csrf/")

        self.assertIn("csrftoken", client.cookies)

        csrf_token = client.cookies["csrftoken"].value

        response = client.patch(
            self.url,
            {"name": "CSRF Protected Update"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()
        self.assertEqual(
            self.user.name,
            "CSRF Protected Update",
        )

    def test_user_can_update_own_email(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {
                "email": "newowner@example.com"
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.email,
            "newowner@example.com"
        )

        self.assertEqual(
            response.data["email"],
            "newowner@example.com"
        )

    def test_duplicate_email_is_rejected(self):
        User = get_user_model()

        User.objects.create_user(
            email="existing@example.com",
            name="Existing User",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {
                "email": "existing@example.com"
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.email,
            "owner@example.com"
        )

    def test_invalid_email_is_rejected(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.patch(
            self.url,
            {
                "email": "invalid-email"
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("email", response.data)

        self.user.refresh_from_db()

        self.assertEqual(
            self.user.email,
            "owner@example.com"
        )

class StaffProfileTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        self.viewer = User.objects.create_user(
            email="viewer@example.com",
            name="Approved Viewer",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.target = User.objects.create_user(
            email="target@example.com",
            name="Target Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.url = reverse(
            "staff-profile",
            kwargs={"user_id": self.target.id},
        )

    def test_approved_staff_can_view_another_profile(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.target.id)
        self.assertEqual(response.data["name"], self.target.name)
        self.assertEqual(response.data["email"], self.target.email)
        self.assertIn("avatar", response.data)
        self.assertNotIn("status", response.data)
        self.assertIn("date_joined", response.data)
        self.assertNotIn("phone_number", response.data)
        self.assertNotIn("show_phone_number", response.data)

    def test_nonexistent_staff_returns_404(self):
        self.client.force_authenticate(user=self.viewer)

        url = reverse(
            "staff-profile",
            kwargs={"user_id": 999999},
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 404)

    def test_pending_staff_profile_is_not_accessible(self):
        self.target.approval_status = "pending"
        self.target.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_rejected_staff_profile_is_not_accessible(self):
        self.target.approval_status = "rejected"
        self.target.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_inactive_staff_profile_is_not_accessible(self):
        self.target.is_active = False
        self.target.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_user_cannot_view_staff_profile(self):
        response = self.client.get(self.url)

        self.assertIn(response.status_code, [401, 403])

    def test_pending_user_cannot_view_staff_profile(self):
        self.viewer.approval_status = "pending"
        self.viewer.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_rejected_user_cannot_view_staff_profile(self):
        self.viewer.approval_status = "rejected"
        self.viewer.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_inactive_user_cannot_view_staff_profile(self):
        self.viewer.is_active = False
        self.viewer.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)


class StaffListTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        self.viewer = User.objects.create_user(
            email="viewer@example.com",
            name="Approved Viewer",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.approved_staff = User.objects.create_user(
            email="staff@example.com",
            name="Approved Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.pending_staff = User.objects.create_user(
            email="pending@example.com",
            name="Pending Staff",
            password="StrongTestPassword123!",
            approval_status="pending",
            is_active=True,
        )

        self.rejected_staff = User.objects.create_user(
            email="rejected@example.com",
            name="Rejected Staff",
            password="StrongTestPassword123!",
            approval_status="rejected",
            is_active=True,
        )

        self.inactive_staff = User.objects.create_user(
            email="inactive@example.com",
            name="Inactive Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=False,
        )

        self.url = reverse("staff-list")

    def find_user(self, data, user_id):
        index = 0

        while index < len(data):
            if data[index]["id"] == user_id:
                return data[index]
            index += 1

        return None

    def test_approved_user_can_get_staff_directory(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.data, list)

    def test_directory_contains_only_active_approved_staff(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

        self.assertIsNotNone(
            self.find_user(response.data, self.viewer.id)
        )
        self.assertIsNotNone(
            self.find_user(response.data, self.approved_staff.id)
        )

        self.assertIsNone(
            self.find_user(response.data, self.pending_staff.id)
        )
        self.assertIsNone(
            self.find_user(response.data, self.rejected_staff.id)
        )
        self.assertIsNone(
            self.find_user(response.data, self.inactive_staff.id)
        )

    def test_directory_returns_correct_fields(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        staff = self.find_user(
            response.data,
            self.approved_staff.id,
        )

        self.assertIsNotNone(staff)
        self.assertEqual(
            set(staff.keys()),
            {"id", "name", "email", "avatar"},
        )

        self.assertEqual(
            staff["name"],
            self.approved_staff.name,
        )
        self.assertEqual(
            staff["email"],
            self.approved_staff.email,
        )

    def test_directory_does_not_expose_phone_numbers(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        staff = self.find_user(
            response.data,
            self.approved_staff.id,
        )

        self.assertIsNotNone(staff)
        self.assertNotIn("phone_number", staff)
        self.assertNotIn("show_phone_number", staff)

    def test_directory_does_not_expose_sensitive_fields(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        staff = self.find_user(
            response.data,
            self.approved_staff.id,
        )

        self.assertNotIn("password", staff)
        self.assertNotIn("is_staff", staff)
        self.assertNotIn("is_superuser", staff)
        self.assertNotIn("is_active", staff)
        self.assertNotIn("approval_status", staff)

    def test_unauthenticated_user_cannot_access_directory(self):
        response = self.client.get(self.url)

        self.assertIn(response.status_code, [401, 403])

    def test_pending_user_cannot_access_directory(self):
        self.client.force_authenticate(user=self.pending_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_rejected_user_cannot_access_directory(self):
        self.client.force_authenticate(user=self.rejected_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_inactive_user_cannot_access_directory(self):
        self.client.force_authenticate(user=self.inactive_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_post_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.post(
            self.url,
            {"name": "New Staff"},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

    
    def test_admin_can_see_active_and_inactive_staff(self):
        User = get_user_model()

        admin = User.objects.create_superuser(
            email="admin@example.com",
            name="Hospital Admin",
            password="StrongTestPassword123!",
        )

        self.client.force_authenticate(user=admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 4)

        self.assertIsNotNone(
            self.find_user(response.data, admin.id)
        )
        self.assertIsNotNone(
            self.find_user(response.data, self.viewer.id)
        )
        self.assertIsNotNone(
            self.find_user(response.data, self.approved_staff.id)
        )
        self.assertIsNotNone(
            self.find_user(response.data, self.inactive_staff.id)
        )

        self.assertIsNone(
            self.find_user(response.data, self.pending_staff.id)
        )
        self.assertIsNone(
            self.find_user(response.data, self.rejected_staff.id)
        )

    def test_admin_receives_account_activation_status(self):
        User = get_user_model()

        admin = User.objects.create_superuser(
            email="admin@example.com",
            name="Hospital Admin",
            password="StrongTestPassword123!",
        )

        self.client.force_authenticate(user=admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        active_staff = self.find_user(
            response.data,
            self.approved_staff.id,
        )
        inactive_staff = self.find_user(
            response.data,
            self.inactive_staff.id,
        )

        self.assertIsNotNone(active_staff)
        self.assertIsNotNone(inactive_staff)

        self.assertTrue(active_staff["is_active"])
        self.assertFalse(inactive_staff["is_active"])

        self.assertEqual(
            set(active_staff.keys()),
            {
                "id",
                "name",
                "email",
                "avatar",
                "is_active",
                "profession",
                "is_department_admin",
                "can_edit",
                "can_request_delete",
                "can_activate",
                "can_deactivate",
                "can_be_department_admin",
            },
        )

    def test_admin_directory_does_not_expose_private_fields(self):
        User = get_user_model()

        admin = User.objects.create_superuser(
            email="admin@example.com",
            name="Hospital Admin",
            password="StrongTestPassword123!",
        )

        self.client.force_authenticate(user=admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        staff = self.find_user(
            response.data,
            self.approved_staff.id,
        )

        self.assertIsNotNone(staff)
        self.assertNotIn("phone_number", staff)
        self.assertNotIn("show_phone_number", staff)
        self.assertNotIn("password", staff)
        self.assertNotIn("is_superuser", staff)
        self.assertNotIn("approval_status", staff)

class StaffPersonalInfoProtectionTests(APITestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.superuser = User.objects.create_superuser(
            email="superuser@example.com",
            name="System Superuser",
            password="StrongTestPassword123!",
        )

        cls.department_admin = User.objects.create_user(
            email="admin@example.com",
            name="Emergency Administrator",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        cls.staff = User.objects.create_user(
            email="nurse@example.com",
            name="Original Nurse",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        cls.regular_user = User.objects.create_user(
            email="regular@example.com",
            name="Regular Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        cls.department = Department.objects.create(
            name="Emergency"
        )

        cls.administrator_role = Role.objects.get(
            name="Administrator"
        )

        cls.nurse_role = Role.objects.get(
            name="Nurse"
        )

        DepartmentMembership.objects.create(
            user=cls.department_admin,
            department=cls.department,
            role=cls.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=cls.staff,
            department=cls.department,
            role=cls.nurse_role,
        )

        cls.staff_profile_url = reverse(
            "staff-profile",
            kwargs={"user_id": cls.staff.id},
        )

        cls.me_url = reverse("me")

    def test_superuser_cannot_edit_other_staff_personal_info(self):
        self.client.force_authenticate(user=self.superuser)

        response = self.client.patch(
            self.staff_profile_url,
            {
                "name": "Changed Name",
                "email": "changed@example.com",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED
        )

        self.staff.refresh_from_db()

        self.assertEqual(self.staff.name, "Original Nurse")
        self.assertEqual(self.staff.email, "nurse@example.com")

    def test_department_admin_cannot_edit_other_staff_personal_info(self):
        self.client.force_authenticate(user=self.department_admin)

        response = self.client.patch(
            self.staff_profile_url,
            {
                "name": "Changed Name",
                "email": "changed@example.com",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED
        )

        self.staff.refresh_from_db()

        self.assertEqual(self.staff.name, "Original Nurse")
        self.assertEqual(self.staff.email, "nurse@example.com")

    def test_regular_staff_cannot_edit_other_staff_personal_info(self):
        self.client.force_authenticate(user=self.regular_user)

        response = self.client.patch(
            self.staff_profile_url,
            {
                "name": "Changed Name",
                "email": "changed@example.com",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED
        )

        self.staff.refresh_from_db()

        self.assertEqual(self.staff.name, "Original Nurse")
        self.assertEqual(self.staff.email, "nurse@example.com")

    def test_department_admin_can_update_own_personal_info(self):
        self.client.force_authenticate(user=self.department_admin)

        response = self.client.patch(
            self.me_url,
            {
                "name": "Sara Updated",
                "email": "sara.updated@example.com",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK
        )

        self.department_admin.refresh_from_db()

        self.assertEqual(
            self.department_admin.name,
            "Sara Updated"
        )

        self.assertEqual(
            self.department_admin.email,
            "sara.updated@example.com"
        )

        self.staff.refresh_from_db()

        self.assertEqual(self.staff.name, "Original Nurse")
        self.assertEqual(self.staff.email, "nurse@example.com")


class DeactivateStaffTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            name="Hospital Admin",
            password="StrongTestPassword123!",
        )

        self.staff = User.objects.create_user(
            email="staff@example.com",
            name="Approved Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.regular_user = User.objects.create_user(
            email="regular@example.com",
            name="Regular Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.url = reverse(
            "admin-staff-deactivate",
            kwargs={"user_id": self.staff.id},
        )

    def test_admin_can_deactivate_approved_staff(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {"message": "Staff account deactivated successfully."},
        )

        self.staff.refresh_from_db()

        self.assertFalse(self.staff.is_active)
        self.assertEqual(
            self.staff.approval_status,
            "approved",
        )

    def test_deactivating_twice_returns_409(self):
        self.client.force_authenticate(user=self.admin)

        first_response = self.client.post(self.url)
        second_response = self.client.post(self.url)

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 409)
        self.assertEqual(
            second_response.data["message"],
            "This account is already deactivated.",
        )

    def test_deactivated_staff_loses_access(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)

        self.staff.refresh_from_db()
        self.client.force_authenticate(user=self.staff)

        response = self.client.get(reverse("me"))

        self.assertEqual(response.status_code, 403)

    def test_regular_user_cannot_deactivate_staff(self):
        self.client.force_authenticate(user=self.regular_user)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_unauthenticated_user_cannot_deactivate_staff(self):
        response = self.client.post(self.url)

        self.assertIn(response.status_code, [401, 403])

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_pending_admin_cannot_deactivate_staff(self):
        self.admin.approval_status = "pending"
        self.admin.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_rejected_admin_cannot_deactivate_staff(self):
        self.admin.approval_status = "rejected"
        self.admin.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_inactive_admin_cannot_deactivate_staff(self):
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_admin_cannot_deactivate_own_account(self):
        self.client.force_authenticate(user=self.admin)

        url = reverse(
            "admin-staff-deactivate",
            kwargs={"user_id": self.admin.id},
        )

        response = self.client.post(url)

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.data["message"],
            "You cannot deactivate your own account.",
        )

        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_pending_target_returns_404(self):
        self.staff.approval_status = "pending"
        self.staff.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 404)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_rejected_target_returns_404(self):
        self.staff.approval_status = "rejected"
        self.staff.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 404)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_nonexistent_target_returns_404(self):
        self.client.force_authenticate(user=self.admin)

        url = reverse(
            "admin-staff-deactivate",
            kwargs={"user_id": 999999},
        )

        response = self.client.post(url)

        self.assertEqual(response.status_code, 404)

    def test_already_inactive_staff_returns_409(self):
        self.staff.is_active = False
        self.staff.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 409)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)
        self.assertEqual(
            self.staff.approval_status,
            "approved",
        )

    def test_get_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)

    def test_patch_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            self.url,
            {"is_active": False},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_post_without_csrf_token_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)

        response = client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_post_with_valid_csrf_token_succeeds(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)

        client.get(reverse("csrf"))

        self.assertIn("csrftoken", client.cookies)

        csrf_token = client.cookies["csrftoken"].value

        response = client.post(
            self.url,
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)

        self.staff.refresh_from_db()

        self.assertFalse(self.staff.is_active)
        self.assertEqual(
            self.staff.approval_status,
            "approved",
        )


class ActivateStaffTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            name="Hospital Admin",
            password="StrongTestPassword123!",
        )

        self.staff = User.objects.create_user(
            email="staff@example.com",
            name="Deactivated Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=False,
        )

        self.active_staff = User.objects.create_user(
            email="active@example.com",
            name="Active Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.regular_user = User.objects.create_user(
            email="regular@example.com",
            name="Regular Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.url = reverse(
            "admin-staff-activate",
            kwargs={"user_id": self.staff.id},
        )

    def test_admin_can_activate_deactivated_staff(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {"message": "Staff account activated successfully."},
        )

        self.staff.refresh_from_db()

        self.assertTrue(self.staff.is_active)
        self.assertEqual(
            self.staff.approval_status,
            "approved",
        )

    def test_activated_staff_regains_access(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)
        self.assertEqual(response.status_code, 200)

        self.staff.refresh_from_db()
        self.client.force_authenticate(user=self.staff)

        response = self.client.get(reverse("me"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["id"],
            self.staff.id,
        )

    def test_already_active_staff_returns_409(self):
        self.client.force_authenticate(user=self.admin)

        url = reverse(
            "admin-staff-activate",
            kwargs={"user_id": self.active_staff.id},
        )

        response = self.client.post(url)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.data["message"],
            "This account is already activated.",
        )

        self.active_staff.refresh_from_db()
        self.assertTrue(self.active_staff.is_active)

    def test_activating_twice_returns_409(self):
        self.client.force_authenticate(user=self.admin)

        first_response = self.client.post(self.url)
        second_response = self.client.post(self.url)

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 409)
        self.assertEqual(
            second_response.data["message"],
            "This account is already activated.",
        )

        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)

    def test_pending_target_returns_404(self):
        self.staff.approval_status = "pending"
        self.staff.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 404)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_rejected_target_returns_404(self):
        self.staff.approval_status = "rejected"
        self.staff.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 404)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_nonexistent_target_returns_404(self):
        self.client.force_authenticate(user=self.admin)

        url = reverse(
            "admin-staff-activate",
            kwargs={"user_id": 999999},
        )

        response = self.client.post(url)

        self.assertEqual(response.status_code, 404)

    def test_regular_user_cannot_activate_staff(self):
        self.client.force_authenticate(user=self.regular_user)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_unauthenticated_user_cannot_activate_staff(self):
        response = self.client.post(self.url)

        self.assertIn(response.status_code, [401, 403])

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_pending_admin_cannot_activate_staff(self):
        self.admin.approval_status = "pending"
        self.admin.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_rejected_admin_cannot_activate_staff(self):
        self.admin.approval_status = "rejected"
        self.admin.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_inactive_admin_cannot_activate_staff(self):
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_inactive_admin_cannot_reactivate_self(self):
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.admin)

        url = reverse(
            "admin-staff-activate",
            kwargs={"user_id": self.admin.id},
        )

        response = self.client.post(url)

        self.assertEqual(response.status_code, 403)

        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_active)

    def test_get_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_patch_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            self.url,
            {"is_active": True},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_post_without_csrf_token_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)

        response = client.post(self.url)

        self.assertEqual(response.status_code, 403)

        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)

    def test_post_with_valid_csrf_token_succeeds(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)

        client.get(reverse("csrf"))

        self.assertIn("csrftoken", client.cookies)

        csrf_token = client.cookies["csrftoken"].value

        response = client.post(
            self.url,
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 200)

        self.staff.refresh_from_db()

        self.assertTrue(self.staff.is_active)
        self.assertEqual(
            self.staff.approval_status,
            "approved",
        )


class DepartmentRoleMembershipModelTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.user = User.objects.create_user(
            email="sara@example.com",
            name="Sara",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.other_user = User.objects.create_user(
            email="youssef@example.com",
            name="Youssef",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.emergency = Department.objects.create(
            name="Emergency",
            description="Emergency medical services",
        )

        self.cardiology = Department.objects.create(
            name="Cardiology",
            description="Heart-related medical services",
        )

        self.nurse = Role.objects.get(
            name="Nurse")

        self.doctor = Role.objects.get(
            name="Doctor")

    def create_membership(self):
        return DepartmentMembership.objects.create(
            user=self.user,
            department=self.emergency,
            role=self.nurse,
        )

    # Department tests

    def test_department_creation(self):
        self.assertEqual(self.emergency.name, "Emergency")
        self.assertEqual(
            self.emergency.description,
            "Emergency medical services",
        )
        self.assertIsNotNone(self.emergency.id)
        self.assertEqual(str(self.emergency), "Emergency")

    def test_department_description_is_optional(self):
        department = Department.objects.create(
            name="Pediatrics",
        )

        self.assertEqual(department.description, "")

    def test_duplicate_department_name_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Department.objects.create(
                    name="Emergency",
                )

        self.assertEqual(
            Department.objects.filter(name="Emergency").count(),
            1,
        )

    # Role tests

    def test_role_creation(self):
        role = Role.objects.create(
            name="Test Role",
            description="A role created for testing.",
        )

        self.assertEqual(role.name, "Test Role")
        self.assertEqual(
            role.description,
            "A role created for testing.",
        )
        self.assertIsNotNone(role.id)
        self.assertEqual(str(role), "Test Role")

    def test_role_description_is_optional(self):
        role = Role.objects.create(
            name="Coordinator",
        )

        self.assertEqual(role.description, "")

    def test_duplicate_role_name_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Role.objects.create(
                    name="Nurse",
                )

        self.assertEqual(
            Role.objects.filter(name="Nurse").count(),
            1,
        )

    # DepartmentMembership tests

    def test_membership_creation(self):
        membership = self.create_membership()

        self.assertIsNotNone(membership.id)
        self.assertEqual(membership.user, self.user)
        self.assertEqual(
            membership.department,
            self.emergency,
        )
        self.assertEqual(membership.role, self.nurse)

    def test_membership_string_representation(self):
        membership = self.create_membership()

        self.assertEqual(
            str(membership),
            "Sara - Emergency - Nurse",
        )

    def test_user_can_belong_to_multiple_departments(self):
        self.create_membership()

        DepartmentMembership.objects.create(
            user=self.user,
            department=self.cardiology,
            role=self.doctor,
        )

        memberships = DepartmentMembership.objects.filter(
            user=self.user,
        )

        self.assertEqual(memberships.count(), 2)

    def test_different_users_can_join_same_department(self):
        self.create_membership()

        DepartmentMembership.objects.create(
            user=self.other_user,
            department=self.emergency,
            role=self.doctor,
        )

        self.assertEqual(
            DepartmentMembership.objects.filter(
                department=self.emergency,
            ).count(),
            2,
        )

    def test_duplicate_membership_is_rejected(self):
        self.create_membership()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                DepartmentMembership.objects.create(
                    user=self.user,
                    department=self.emergency,
                    role=self.nurse,
                )

        self.assertEqual(
            DepartmentMembership.objects.count(),
            1,
        )

    def test_same_department_with_different_role_is_rejected(self):
        self.create_membership()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                DepartmentMembership.objects.create(
                    user=self.user,
                    department=self.emergency,
                    role=self.doctor,
                )

        self.assertEqual(
            DepartmentMembership.objects.count(),
            1,
        )

    # CASCADE and PROTECT tests

    def test_deleting_user_cascades_to_memberships(self):
        self.create_membership()

        DepartmentMembership.objects.create(
            user=self.user,
            department=self.cardiology,
            role=self.doctor,
        )

        self.user.delete()

        self.assertEqual(
            DepartmentMembership.objects.count(),
            0,
        )

        self.assertTrue(
            Department.objects.filter(
                id=self.emergency.id
            ).exists()
        )
        self.assertTrue(
            Role.objects.filter(id=self.nurse.id).exists()
        )

    def test_deleting_assigned_department_is_protected(self):
        self.create_membership()

        with self.assertRaises(ProtectedError):
            self.emergency.delete()

        self.assertTrue(
            Department.objects.filter(
                id=self.emergency.id,
            ).exists()
        )
        self.assertEqual(
            DepartmentMembership.objects.count(),
            1,
        )

    def test_deleting_assigned_role_is_protected(self):
        self.create_membership()

        with self.assertRaises(ProtectedError):
            self.nurse.delete()

        self.assertTrue(
            Role.objects.filter(id=self.nurse.id).exists()
        )
        self.assertEqual(
            DepartmentMembership.objects.count(),
            1,
        )

    def test_unassigned_department_and_role_can_be_deleted(self):
        department_id = self.cardiology.id
        role_id = self.doctor.id

        self.cardiology.delete()
        self.doctor.delete()

        self.assertFalse(
            Department.objects.filter(
                id=department_id,
            ).exists()
        )
        self.assertFalse(
            Role.objects.filter(id=role_id).exists()
        )

    def test_deleting_membership_preserves_related_objects(self):
        membership = self.create_membership()
        membership_id = membership.id

        membership.delete()

        self.assertFalse(
            DepartmentMembership.objects.filter(
                id=membership_id,
            ).exists()
        )
        self.assertTrue(
            Department.objects.filter(
                id=self.emergency.id,
            ).exists()
        )
        self.assertTrue(
            Role.objects.filter(id=self.nurse.id).exists()
        )
        self.assertTrue(
            get_user_model().objects.filter(
                id=self.user.id,
            ).exists()
        )

class DepartmentListCreateTests(APITestCase):

    def setUp(self):
        User = get_user_model()

        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            name="Hospital Admin",
            password="StrongTestPassword123!",
        )

        self.staff = User.objects.create_user(
            email="staff@example.com",
            name="Approved Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.department_admin = User.objects.create_user(
            email="department.admin@example.com",
            name="Emergency Administrator",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.cardiology_admin = User.objects.create_user(
            email="cardiology.admin@example.com",
            name="Cardiology Administrator",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        self.pending_user = User.objects.create_user(
            email="pending@example.com",
            name="Pending Staff",
            password="StrongTestPassword123!",
            approval_status="pending",
            is_active=True,
        )

        self.rejected_user = User.objects.create_user(
            email="rejected@example.com",
            name="Rejected Staff",
            password="StrongTestPassword123!",
            approval_status="rejected",
            is_active=True,
        )

        self.inactive_user = User.objects.create_user(
            email="inactive@example.com",
            name="Inactive Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=False,
        )

        self.emergency = Department.objects.create(
            name="Emergency",
            description="Emergency medical services",
        )

        self.cardiology = Department.objects.create(
            name="Cardiology",
            description="Heart-related medical services",
        )

        self.administrator_role = Role.objects.get(name="Administrator")
        self.staff.requested_role = Role.objects.get(name="Doctor")
        self.staff.save(update_fields=["requested_role"])
        self.administrator_membership = DepartmentMembership.objects.create(
            user=self.department_admin,
            department=self.emergency,
            role=self.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=self.cardiology_admin,
            department=self.cardiology,
            role=self.administrator_role,
        )

        self.url = reverse("department-list-create")

    def valid_payload(self, name="Neurology"):
        return {
            "name": name,
            "description": "Nervous system care",
            "administrator": self.staff.id,
        }

    # Public department listing

    def test_approved_staff_can_list_departments(self):
        self.client.force_authenticate(user=self.staff)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)
        self.assertEqual(response.data[0]["id"], self.emergency.id)
        self.assertEqual(response.data[1]["id"], self.cardiology.id)
        self.assertEqual(response.data[0]["name"], "Emergency")
        self.assertIn("administrator", response.data[0])
        self.assertIn("created_at", response.data[0])
        self.assertIn("updated_at", response.data[0])

    def test_admin_can_list_departments(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

        self.assertEqual(
            set(response.data[0].keys()),
            {
                "id",
                "name",
                "description",
                "is_active",
                "accepts_new_tasks",
                "created_at",
                "updated_at",
                "administrator",
            },
        )

        self.assertTrue(response.data[0]["is_active"])
        self.assertTrue(response.data[0]["accepts_new_tasks"])

    def test_unauthenticated_user_can_list_departments(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)
        self.assertNotIn("administrator", response.data[0])
        self.assertNotIn("created_at", response.data[0])
        self.assertNotIn("updated_at", response.data[0])

    def test_pending_user_can_list_departments(self):
        self.client.force_authenticate(user=self.pending_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_rejected_user_can_list_departments(self):
        self.client.force_authenticate(user=self.rejected_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_inactive_user_can_list_departments(self):
        self.client.force_authenticate(user=self.inactive_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_inactive_department_still_appears_in_listing(self):
        self.cardiology.is_active = False
        self.cardiology.save(update_fields=["is_active"])

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)
        self.assertFalse(response.data[1]["is_active"])

    # Successful department creation

    def test_admin_can_create_department(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            {
                "name": "Pediatrics",
                "description": "Healthcare for children",
                "administrator": self.staff.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Pediatrics")
        self.assertEqual(
            response.data["description"],
            "Healthcare for children",
        )

        self.assertTrue(response.data["is_active"])
        self.assertTrue(response.data["accepts_new_tasks"])

        self.assertIn("id", response.data)
        self.assertNotIn("administrator", response.data)
        self.assertEqual(Department.objects.count(), 3)

        department = Department.objects.get(name="Pediatrics")

        self.assertTrue(department.is_active)
        self.assertTrue(department.accepts_new_tasks)

        self.assertTrue(
            DepartmentMembership.objects.filter(
                user=self.staff,
                department=department,
                role=self.administrator_role,
            ).exists()
        )

        self.assertEqual(
            DepartmentMembership.objects.filter(
                department=department,
                role=self.administrator_role,
            ).count(),
            1,
        )
    
    def test_department_accepts_new_tasks_is_read_only_on_creation(self):
        self.client.force_authenticate(user=self.admin)

        payload = self.valid_payload()
        payload["accepts_new_tasks"] = False

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["accepts_new_tasks"])

        department = Department.objects.get(name="Neurology")

        self.assertTrue(department.accepts_new_tasks)

    def test_department_admin_can_create_department(self):
        self.assertFalse(self.department_admin.is_staff)
        self.assertFalse(self.department_admin.is_superuser)
        self.client.force_authenticate(user=self.department_admin)

        response = self.client.post(
            self.url,
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        department = Department.objects.get(name="Neurology")
        self.assertTrue(
            DepartmentMembership.objects.filter(
                user=self.staff,
                department=department,
                role=self.administrator_role,
            ).exists()
        )

    def test_admin_can_create_department_without_description(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            self.url,
            {"name": "Neurology", "administrator": self.staff.id},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Neurology")
        self.assertEqual(response.data["description"], "")
        self.assertTrue(Department.objects.filter(name="Neurology").exists())

    def test_department_id_is_read_only(self):
        self.client.force_authenticate(user=self.admin)
        payload = self.valid_payload("Surgery")
        payload["id"] = 999999

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertNotEqual(response.data["id"], 999999)
        self.assertEqual(response.data["name"], "Surgery")

    def test_department_is_active_is_read_only_on_creation(self):
        self.client.force_authenticate(user=self.admin)
        payload = self.valid_payload()
        payload["is_active"] = False

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["is_active"])
        self.assertTrue(Department.objects.get(name="Neurology").is_active)

    # Permissions

    def test_regular_staff_cannot_create_department(self):
        self.client.force_authenticate(user=self.staff)
        response = self.client.post(
            self.url, self.valid_payload(), format="json"
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.data["message"], "Administrator access required."
        )
        self.assertFalse(Department.objects.filter(name="Neurology").exists())

    def test_unauthenticated_user_cannot_create_department(self):
        response = self.client.post(
            self.url, self.valid_payload(), format="json"
        )

        self.assertIn(response.status_code, [401, 403])
        self.assertEqual(Department.objects.count(), 2)

    def test_pending_admin_cannot_create_department(self):
        self.admin.approval_status = "pending"
        self.admin.save(update_fields=["approval_status"])
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url, self.valid_payload(), format="json"
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Department.objects.count(), 2)

    def test_rejected_admin_cannot_create_department(self):
        self.admin.approval_status = "rejected"
        self.admin.save(update_fields=["approval_status"])
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url, self.valid_payload(), format="json"
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Department.objects.count(), 2)

    def test_inactive_admin_cannot_create_department(self):
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url, self.valid_payload(), format="json"
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Department.objects.count(), 2)

    def test_admin_with_only_inactive_department_cannot_create_department(self):
        self.emergency.is_active = False
        self.emergency.save(update_fields=["is_active"])
        self.client.force_authenticate(user=self.department_admin)

        response = self.client.post(
            self.url, self.valid_payload(), format="json"
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Department.objects.count(), 2)

    # Validation

    def test_missing_administrator_is_rejected(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            self.url, {"name": "Neurology"}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("administrator", response.data)
        self.assertEqual(Department.objects.count(), 2)

    def test_inactive_administrator_is_rejected(self):
        self.client.force_authenticate(user=self.admin)
        payload = self.valid_payload()
        payload["administrator"] = self.inactive_user.id

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("administrator", response.data)
        self.assertEqual(Department.objects.count(), 2)

    def test_pending_administrator_is_rejected(self):
        self.client.force_authenticate(user=self.admin)
        payload = self.valid_payload()
        payload["administrator"] = self.pending_user.id

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("administrator", response.data)
        self.assertEqual(Department.objects.count(), 2)

    def test_rejected_administrator_is_rejected(self):
        self.client.force_authenticate(user=self.admin)
        payload = self.valid_payload()
        payload["administrator"] = self.rejected_user.id

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("administrator", response.data)
        self.assertEqual(Department.objects.count(), 2)

    def test_nonexistent_administrator_is_rejected(self):
        self.client.force_authenticate(user=self.admin)
        payload = self.valid_payload()
        payload["administrator"] = 999999

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("administrator", response.data)
        self.assertEqual(Department.objects.count(), 2)

    def test_duplicate_department_name_is_rejected(self):
        self.client.force_authenticate(user=self.admin)
        payload = self.valid_payload("Emergency")

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)
        self.assertEqual(Department.objects.count(), 2)

    def test_missing_department_name_is_rejected(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            self.url,
            {"description": "No name", "administrator": self.staff.id},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)
        self.assertEqual(Department.objects.count(), 2)

    def test_empty_department_name_is_rejected(self):
        self.client.force_authenticate(user=self.admin)
        payload = self.valid_payload()
        payload["name"] = ""

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)
        self.assertEqual(Department.objects.count(), 2)

    def test_department_name_exceeding_max_length_is_rejected(self):
        self.client.force_authenticate(user=self.admin)
        payload = self.valid_payload()
        payload["name"] = "A" * 101

        response = self.client.post(self.url, payload, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)
        self.assertEqual(Department.objects.count(), 2)

    # CSRF

    def test_post_without_csrf_token_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)

        response = client.post(
            self.url, self.valid_payload(), format="json"
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Department.objects.filter(name="Neurology").exists())

    def test_post_with_valid_csrf_token_succeeds(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)
        client.get(reverse("csrf"))
        self.assertIn("csrftoken", client.cookies)

        csrf_token = client.cookies["csrftoken"].value
        response = client.post(
            self.url,
            self.valid_payload(),
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(Department.objects.filter(name="Neurology").exists())

    # Unsupported HTTP methods

    def test_patch_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.patch(
            self.url, {"name": "Changed"}, format="json"
        )

        self.assertEqual(response.status_code, 405)
        self.assertEqual(Department.objects.count(), 2)

class DepartmentMembershipListCreateTests(APITestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.admin = User.objects.create_superuser(
            email="admin@example.com",
            name="Hospital Admin",
            password="StrongTestPassword123!",
        )

        cls.viewer = User.objects.create_user(
            email="viewer@example.com",
            name="Approved Viewer",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        cls.staff = User.objects.create_user(
            email="staff@example.com",
            name="Approved Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        cls.inactive_staff = User.objects.create_user(
            email="inactive@example.com",
            name="Inactive Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=False,
        )

        cls.pending_staff = User.objects.create_user(
            email="pending@example.com",
            name="Pending Staff",
            password="StrongTestPassword123!",
            approval_status="pending",
            is_active=True,
        )

        cls.rejected_staff = User.objects.create_user(
            email="rejected@example.com",
            name="Rejected Staff",
            password="StrongTestPassword123!",
            approval_status="rejected",
            is_active=True,
        )

        cls.emergency = Department.objects.create(
            name="Emergency",
        )

        cls.cardiology = Department.objects.create(
            name="Cardiology",
        )

        cls.nurse = Role.objects.get(name="Nurse")
        cls.doctor = Role.objects.get(name="Doctor")
        cls.viewer.requested_role = cls.doctor
        cls.viewer.save(update_fields=["requested_role"])

        cls.staff.requested_role = cls.nurse
        cls.staff.save(update_fields=["requested_role"])

        cls.active_membership = DepartmentMembership.objects.create(
            user=cls.staff,
            department=cls.emergency,
            role=cls.nurse,
        )

        cls.inactive_membership = DepartmentMembership.objects.create(
            user=cls.inactive_staff,
            department=cls.emergency,
            role=cls.doctor,
        )

        cls.pending_membership = DepartmentMembership.objects.create(
            user=cls.pending_staff,
            department=cls.cardiology,
            role=cls.nurse,
        )

        cls.rejected_membership = DepartmentMembership.objects.create(
            user=cls.rejected_staff,
            department=cls.cardiology,
            role=cls.doctor,
        )

        cls.url = reverse("membership-list-create")

    def valid_payload(self):
        return {
            "user": self.viewer.id,
            "department": self.cardiology.id,
        }

    # GET: Membership listing

    def test_approved_staff_can_list_memberships(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            response.data[0]["id"],
            self.active_membership.id,
        )

    def test_admin_can_list_all_memberships(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 4)

        ids = set(item["id"] for item in response.data)

        self.assertEqual(
            ids,
            {
                self.active_membership.id,
                self.inactive_membership.id,
                self.pending_membership.id,
                self.rejected_membership.id,
            },
        )

    def test_regular_staff_can_filter_by_department(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(
            self.url,
            {"department_id": self.emergency.id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            response.data[0]["department"],
            self.emergency.id,
        )

    def test_admin_can_filter_by_department(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(
            self.url,
            {"department_id": self.emergency.id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_nonexistent_department_filter_returns_empty_list(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(
            self.url,
            {"department_id": 999999},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_membership_response_contains_correct_fields(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        membership = response.data[0]

        self.assertEqual(
            set(membership.keys()),
            {
                "id",
                "user",
                "department",
                "role",
                "user_name",
                "user_avatar",
                "profession",
                "role_name",
                "is_active",
            },
        )
        self.assertEqual(membership["user"], self.staff.id)
        self.assertEqual(
            membership["department"],
            self.emergency.id,
        )
        self.assertEqual(membership["role"], self.nurse.id)

        self.assertEqual(
            membership["user_name"],
            self.staff.name,
        )

        self.assertEqual(
            membership["user_avatar"],
            self.staff.avatar,
        )

        self.assertEqual(
            membership["role_name"],
            self.nurse.name,
        )

        self.assertEqual(
            membership["is_active"],
            self.staff.is_active,
        )

    # GET: Query parameter validation

    def test_non_numeric_department_id_is_rejected(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(
            self.url,
            {"department_id": "abc"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("department_id", response.data)

    def test_zero_department_id_is_rejected(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(
            self.url,
            {"department_id": "0"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("department_id", response.data)

    def test_negative_department_id_is_rejected(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(
            self.url,
            {"department_id": "-5"},
        )

        self.assertEqual(response.status_code, 400)

    def test_empty_department_id_is_rejected(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(
            self.url,
            {"department_id": ""},
        )

        self.assertEqual(response.status_code, 400)

    # GET: Permissions

    def test_unauthenticated_user_cannot_list(self):
        response = self.client.get(self.url)

        self.assertIn(response.status_code, [401, 403])

    def test_pending_user_cannot_list(self):
        self.client.force_authenticate(user=self.pending_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_rejected_user_cannot_list(self):
        self.client.force_authenticate(user=self.rejected_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_inactive_user_cannot_list(self):
        self.client.force_authenticate(user=self.inactive_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    # POST: Successful creation

    def test_admin_can_create_membership(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertIn("id", response.data)
        self.assertEqual(
            response.data["user"],
            self.viewer.id,
        )
        self.assertEqual(
            response.data["department"],
            self.cardiology.id,
        )
        self.assertEqual(
            response.data["role"],
            self.doctor.id,
        )

        self.assertTrue(
            DepartmentMembership.objects.filter(
                user=self.viewer,
                department=self.cardiology,
                role=self.doctor,
            ).exists()
        )

    def test_user_can_have_multiple_departments(self):

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            {
                "user": self.staff.id,
                "department": self.cardiology.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        self.assertEqual(
            DepartmentMembership.objects.filter(
                user=self.staff,
            ).count(),
            2,
        )

        membership = DepartmentMembership.objects.get(
            user=self.staff,
            department=self.cardiology,
        )

        self.assertEqual(
            membership.role,
            self.nurse,
        )

    # POST: Uniqueness

    def test_duplicate_membership_is_rejected(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            {
                "user": self.staff.id,
                "department": self.emergency.id,
                "role": self.nurse.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            DepartmentMembership.objects.count(),
            4,
        )

    def test_same_department_different_role_is_rejected(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            {
                "user": self.staff.id,
                "department": self.emergency.id,
                "role": self.doctor.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            DepartmentMembership.objects.count(),
            4,
        )

    # POST: Staff eligibility

    def test_inactive_staff_cannot_be_assigned(self):

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            {
                "user": self.inactive_staff.id,
                "department": self.cardiology.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("user", response.data)

    def test_pending_staff_cannot_be_assigned(self):

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            {
                "user": self.pending_staff.id,
                "department": self.emergency.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("user", response.data)

    def test_rejected_staff_cannot_be_assigned(self):

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            {
                "user": self.rejected_staff.id,
                "department": self.emergency.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("user", response.data)

    # POST: Invalid references and missing fields

    def test_nonexistent_user_is_rejected(self):
        self.client.force_authenticate(user=self.admin)

        payload = self.valid_payload()
        payload["user"] = 999999

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("user", response.data)

    def test_nonexistent_department_is_rejected(self):
        self.client.force_authenticate(user=self.admin)

        payload = self.valid_payload()
        payload["department"] = 999999

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("department", response.data)

    def test_nonexistent_role_is_rejected(self):
        self.client.force_authenticate(user=self.admin)

        payload = self.valid_payload()
        payload["role"] = 999999

        response = self.client.post(
            self.url,
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("role", response.data)

    def test_missing_role_is_allowed_and_inferred(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        membership = DepartmentMembership.objects.get(
            user=self.viewer,
            department=self.cardiology,
        )

        self.assertEqual(membership.role, self.doctor)

    # POST: Permissions

    def test_regular_staff_cannot_create_membership(self):
        self.client.force_authenticate(user=self.viewer)

        response = self.client.post(
            self.url,
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.data["message"],
            "Administrator access required.",
        )
        self.assertEqual(
            DepartmentMembership.objects.count(),
            4,
        )

    def test_unauthenticated_user_cannot_create(self):
        response = self.client.post(
            self.url,
            self.valid_payload(),
            format="json",
        )

        self.assertIn(response.status_code, [401, 403])

    def test_pending_admin_cannot_create(self):
        self.admin.approval_status = "pending"
        self.admin.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_rejected_admin_cannot_create(self):
        self.admin.approval_status = "rejected"
        self.admin.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_inactive_admin_cannot_create(self):
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    # POST: CSRF protection

    def test_post_without_csrf_token_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)

        response = client.post(
            self.url,
            self.valid_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            DepartmentMembership.objects.count(),
            4,
        )

    def test_post_with_valid_csrf_token_succeeds(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)

        client.get(reverse("csrf"))

        self.assertIn("csrftoken", client.cookies)

        csrf_token = client.cookies["csrftoken"].value

        response = client.post(
            self.url,
            self.valid_payload(),
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 201)

        self.assertTrue(
            DepartmentMembership.objects.filter(
                user=self.viewer,
                department=self.cardiology,
            ).exists()
        )

    # Unsupported HTTP methods

    def test_patch_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            self.url,
            {"role": self.doctor.id},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

    def test_department_admin_can_view_inactive_memberships(self):
        DepartmentMembership.objects.create(
            user=self.viewer,
            department=self.cardiology,
            role=Role.objects.get(name="Administrator"),
        )

        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(
            self.url,
            {"department_id": self.emergency.id},
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(len(response.data), 2)

        ids = {
            response.data[0]["id"],
            response.data[1]["id"],
        }

        self.assertEqual(
            ids,
            {
                self.active_membership.id,
                self.inactive_membership.id,
            },
        )

    def test_department_admin_excludes_unapproved_memberships(self):
        admin_membership = DepartmentMembership.objects.create(
            user=self.viewer,
            department=self.cardiology,
            role=Role.objects.get(name="Administrator"),
        )

        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        ids = set()
        index = 0

        while index < len(response.data):
            ids.add(response.data[index]["id"])
            index += 1

        self.assertEqual(
            ids,
            {
                self.active_membership.id,
                self.inactive_membership.id,
                admin_membership.id,
            },
        )

    def test_inactive_department_admin_has_regular_visibility(self):
        DepartmentMembership.objects.create(
            user=self.viewer,
            department=self.cardiology,
            role=Role.objects.get(name="Administrator"),
        )

        self.cardiology.is_active = False
        self.cardiology.save(
            update_fields=["is_active", "updated_at"]
        )

        self.client.force_authenticate(user=self.viewer)

        response = self.client.get(
            self.url,
            {"department_id": self.emergency.id},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

        self.assertEqual(
            response.data[0]["id"],
            self.active_membership.id,
        )


class DepartmentMembershipDetailTests(APITestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.admin = User.objects.create_superuser(
            email="admin@example.com",
            name="Hospital Admin",
            password="StrongTestPassword123!",
        )

        cls.staff = User.objects.create_user(
            email="staff@example.com",
            name="Approved Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        cls.other_staff = User.objects.create_user(
            email="other@example.com",
            name="Other Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        cls.emergency = Department.objects.create(
            name="Emergency",
        )

        cls.cardiology = Department.objects.create(
            name="Cardiology",
        )

        cls.nurse = Role.objects.get(name="Nurse")
        cls.doctor = Role.objects.get(name="Doctor")

        cls.membership = DepartmentMembership.objects.create(
            user=cls.staff,
            department=cls.emergency,
            role=cls.nurse,
        )

        cls.other_membership = DepartmentMembership.objects.create(
            user=cls.other_staff,
            department=cls.cardiology,
            role=cls.doctor,
        )

        cls.url = reverse(
            "membership-detail",
            kwargs={"membership_id": cls.membership.id},
        )

    def test_membership_role_cannot_be_changed_with_patch(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            self.url,
            {"role": self.doctor.id},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

        self.membership.refresh_from_db()

        self.assertEqual(self.membership.role, self.nurse)

    def test_patch_with_current_membership_role_is_rejected(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            self.url, {"role": self.nurse.id}, format="json"
        )

        self.assertEqual(response.status_code, 405)
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.role, self.nurse)

    def test_patch_cannot_modify_membership_identity(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            self.url,
            {
                "user": self.other_staff.id,
                "department": self.cardiology.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 405)

        self.membership.refresh_from_db()

        self.assertEqual(self.membership.user, self.staff)
        self.assertEqual(self.membership.department, self.emergency)

    def test_unauthenticated_user_cannot_patch(self):
        response = self.client.patch(
            self.url,
            {"role": self.doctor.id},
            format="json",
        )

        self.assertIn(response.status_code, [401, 403])

    # =====================================================
    # DELETE: Successful deletion
    # =====================================================

    def test_admin_can_delete_membership(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")

        self.assertFalse(
            DepartmentMembership.objects.filter(
                id=self.membership.id,
            ).exists()
        )

    def test_delete_preserves_user_department_and_role(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, 204)

        User = get_user_model()

        self.assertTrue(
            User.objects.filter(id=self.staff.id).exists()
        )

        self.assertTrue(
            Department.objects.filter(
                id=self.emergency.id,
            ).exists()
        )

        self.assertTrue(
            Role.objects.filter(id=self.nurse.id).exists()
        )

    def test_delete_preserves_other_memberships(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, 204)

        self.assertTrue(
            DepartmentMembership.objects.filter(
                id=self.other_membership.id,
            ).exists()
        )

        self.assertEqual(
            DepartmentMembership.objects.count(),
            1,
        )

    # =====================================================
    # DELETE: Missing membership
    # =====================================================

    def test_delete_nonexistent_membership_returns_404(self):
        self.client.force_authenticate(user=self.admin)

        url = reverse(
            "membership-detail",
            kwargs={"membership_id": 999999},
        )

        response = self.client.delete(url)

        self.assertEqual(response.status_code, 404)

    def test_deleting_same_membership_twice_returns_404(self):
        self.client.force_authenticate(user=self.admin)

        first_response = self.client.delete(self.url)
        second_response = self.client.delete(self.url)

        self.assertEqual(first_response.status_code, 204)
        self.assertEqual(second_response.status_code, 404)

    # =====================================================
    # DELETE: Permissions
    # =====================================================

    def test_regular_staff_cannot_delete_membership(self):
        self.client.force_authenticate(user=self.staff)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            response.data["message"],
            "Administrator access required.",
        )

        self.assertTrue(
            DepartmentMembership.objects.filter(
                id=self.membership.id,
            ).exists()
        )

    def test_unauthenticated_user_cannot_delete(self):
        response = self.client.delete(self.url)

        self.assertIn(response.status_code, [401, 403])

        self.assertTrue(
            DepartmentMembership.objects.filter(
                id=self.membership.id,
            ).exists()
        )

    def test_pending_admin_cannot_delete(self):
        self.admin.approval_status = "pending"
        self.admin.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, 403)

    def test_rejected_admin_cannot_delete(self):
        self.admin.approval_status = "rejected"
        self.admin.save(update_fields=["approval_status"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, 403)

    def test_inactive_admin_cannot_delete(self):
        self.admin.is_active = False
        self.admin.save(update_fields=["is_active"])

        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, 403)

    # =====================================================
    # DELETE: CSRF protection
    # =====================================================

    def test_delete_without_csrf_token_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)

        response = client.delete(self.url)

        self.assertEqual(response.status_code, 403)

        self.assertTrue(
            DepartmentMembership.objects.filter(
                id=self.membership.id,
            ).exists()
        )

    def test_delete_with_valid_csrf_token_succeeds(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)

        client.get(reverse("csrf"))

        self.assertIn("csrftoken", client.cookies)

        csrf_token = client.cookies["csrftoken"].value

        response = client.delete(
            self.url,
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 204)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                id=self.membership.id,
            ).exists()
        )

    # =====================================================
    # Unsupported HTTP methods
    # =====================================================

    def test_get_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)



class RoleListCreateTests(APITestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.admin = User.objects.create_superuser(
        email="admin@example.com",
            name="Hospital Admin",
            password="StrongTestPassword123!",
        )

        cls.staff = User.objects.create_user(
            email="staff@example.com",
            name="Approved Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        cls.pending_staff = User.objects.create_user(
            email="pending@example.com",
            name="Pending Staff",
            password="StrongTestPassword123!",
            approval_status="pending",
            is_active=True,
        )

        cls.rejected_staff = User.objects.create_user(
            email="rejected@example.com",
            name="Rejected Staff",
            password="StrongTestPassword123!",
            approval_status="rejected",
            is_active=True,
        )

        cls.inactive_staff = User.objects.create_user(
            email="inactive@example.com",
            name="Inactive Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=False,
        )

        cls.nurse = Role.objects.get(name="Nurse")

        cls.doctor = Role.objects.get(name="Doctor")

        cls.url = reverse("role-list-create")

    # =====================================================
    # GET: Public role listing
    # =====================================================

    def test_unauthenticated_user_can_list_roles(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_approved_staff_can_list_roles(self):
        self.client.force_authenticate(user=self.staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_admin_can_list_roles(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_pending_user_can_list_roles(self):
        self.client.force_authenticate(user=self.pending_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_rejected_user_can_list_roles(self):
        self.client.force_authenticate(user=self.rejected_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_inactive_user_can_list_roles(self):
        self.client.force_authenticate(user=self.inactive_staff)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    # =====================================================
    # GET: Response validation
    # =====================================================

    def test_roles_are_ordered_by_id(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]["id"], self.nurse.id)
        self.assertEqual(response.data[1]["id"], self.doctor.id)

    def test_role_response_contains_correct_fields(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        role = response.data[0]

        self.assertEqual(
            set(role.keys()),
            {"id", "name", "description"},
        )

        self.assertEqual(role["id"], self.nurse.id)
        self.assertEqual(role["name"], "Nurse")
        self.assertEqual(
            role["description"],
            "Provides nursing care.",
        )

    def test_empty_role_list_returns_empty_array(self):
        Role.objects.all().delete()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    # =====================================================
    # POST: Role creation is disabled
    # =====================================================

    def test_admin_cannot_create_role(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.url,
            {
                "name": "Coordinator",
                "description": "Coordinates tasks.",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 405)

        self.assertFalse(
            Role.objects.filter(
                name="Coordinator",
            ).exists()
        )

        self.assertEqual(Role.objects.count(), 3)

    def test_unauthenticated_user_cannot_create_role(self):
        response = self.client.post(
            self.url,
            {"name": "Coordinator"},
            format="json",
        )

        self.assertEqual(response.status_code, 405)
        self.assertEqual(Role.objects.count(), 3)

    # =====================================================
    # Unsupported HTTP methods
    # =====================================================

    def test_patch_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.patch(
            self.url,
            {"name": "Updated Role"},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

    def test_delete_method_is_not_allowed(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(self.url)

        self.assertEqual(response.status_code, 405)

        self.assertEqual(Role.objects.count(), 3)

class RolePermissionModelTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.staff = User.objects.create_user(
            email="staff@example.com",
            name="Approved Staff",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )

        cls.nurse = Role.objects.get(name="Nurse")

        # Test-only role, not part of CareFlow's predefined roles
        cls.coordinator = Role.objects.create(
            name="Coordinator",
            description="Coordinates departmental tasks.",
        )

        cls.emergency = Department.objects.create(
            name="Emergency",
        )

    # =====================================================
    # Creating permissions
    # =====================================================

    def test_can_create_role_permission(self):
        permission = RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.view",
        )

        self.assertIsNotNone(permission.id)
        self.assertEqual(permission.role, self.coordinator)
        self.assertEqual(permission.codename, "tasks.view")

        self.assertTrue(
            RolePermission.objects.filter(
                role=self.coordinator,
                codename="tasks.view",
            ).exists()
        )

    def test_role_can_have_multiple_permissions(self):
        RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.view",
        )

        RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.assign",
        )

        RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.reassign",
        )

        self.assertEqual(
            RolePermission.objects.filter(
                role=self.coordinator,
            ).count(),
            3,
        )

    def test_different_roles_can_share_same_permission(self):
        # Nurse already has tasks.view from migration 0007.
        nurse_permission = RolePermission.objects.get(
            role=self.nurse,
            codename="tasks.view",
        )

        coordinator_permission = RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.view",
        )

        self.assertEqual(
            nurse_permission.codename,
            coordinator_permission.codename,
        )

        self.assertNotEqual(
            nurse_permission.role,
            coordinator_permission.role,
        )

        self.assertEqual(
            RolePermission.objects.filter(
                role__in=[self.nurse, self.coordinator],
                codename="tasks.view",
            ).count(),
            2,
        )

    # =====================================================
    # UniqueConstraint
    # =====================================================

    def test_duplicate_role_permission_is_rejected(self):
        RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.assign",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RolePermission.objects.create(
                    role=self.coordinator,
                    codename="tasks.assign",
                )

        self.assertEqual(
            RolePermission.objects.filter(
                role=self.coordinator,
                codename="tasks.assign",
            ).count(),
            1,
        )

    # =====================================================
    # String representation
    # =====================================================

    def test_role_permission_string_representation(self):
        permission = RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.assign",
        )

        self.assertEqual(
            str(permission),
            "Coordinator - tasks.assign",
        )

    # =====================================================
    # Reverse relationship
    # =====================================================

    def test_role_permissions_related_name(self):
        permission1 = RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.view",
        )

        permission2 = RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.assign",
        )

        self.assertEqual(
            self.coordinator.permissions.count(),
            2,
        )

        self.assertIn(
            permission1,
            self.coordinator.permissions.all(),
        )

        self.assertIn(
            permission2,
            self.coordinator.permissions.all(),
        )

    # =====================================================
    # CASCADE: Deleting an unused role
    # =====================================================

    def test_deleting_unused_role_deletes_permissions(self):
        permission = RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.assign",
        )

        permission_id = permission.id
        role_id = self.coordinator.id

        self.coordinator.delete()

        self.assertFalse(
            Role.objects.filter(id=role_id).exists()
        )

        self.assertFalse(
            RolePermission.objects.filter(
                id=permission_id,
            ).exists()
        )

    def test_cascade_preserves_other_roles_permissions(self):
        coordinator_permission = RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.assign",
        )

        # Retrieve the permission inserted by migration 0007.
        nurse_permission = RolePermission.objects.get(
            role=self.nurse,
            codename="tasks.view",
        )

        total_before = RolePermission.objects.count()

        self.coordinator.delete()

        self.assertFalse(
            RolePermission.objects.filter(
                id=coordinator_permission.id,
            ).exists()
        )

        self.assertTrue(
            Role.objects.filter(
                id=self.nurse.id,
            ).exists()
        )

        self.assertTrue(
            RolePermission.objects.filter(
                id=nurse_permission.id,
            ).exists()
        )

        self.assertEqual(
            RolePermission.objects.count(),
            total_before - 1,
        )

    # =====================================================
    # PROTECT: Role assigned to staff
    # =====================================================

    def test_cannot_delete_role_assigned_to_staff(self):
        DepartmentMembership.objects.create(
            user=self.staff,
            department=self.emergency,
            role=self.nurse,
        )

        with self.assertRaises(ProtectedError):
            self.nurse.delete()

        self.assertTrue(
            Role.objects.filter(
                id=self.nurse.id,
            ).exists()
        )

    def test_protected_role_deletion_preserves_permissions(self):
        membership = DepartmentMembership.objects.create(
            user=self.staff,
            department=self.emergency,
            role=self.nurse,
        )

        # This permission already exists.
        permission = RolePermission.objects.get(
            role=self.nurse,
            codename="tasks.view",
        )

        with self.assertRaises(ProtectedError):
            self.nurse.delete()

        self.assertTrue(
            Role.objects.filter(
                id=self.nurse.id,
            ).exists()
        )

        self.assertTrue(
            RolePermission.objects.filter(
                id=permission.id,
            ).exists()
        )

        self.assertTrue(
            DepartmentMembership.objects.filter(
                id=membership.id,
            ).exists()
        )

    # =====================================================
    # Deleting a permission directly
    # =====================================================

    def test_deleting_permission_does_not_delete_role(self):
        permission = RolePermission.objects.create(
            role=self.coordinator,
            codename="tasks.assign",
        )

        permission_id = permission.id

        permission.delete()

        self.assertFalse(
            RolePermission.objects.filter(
                id=permission_id,
            ).exists()
        )

        self.assertTrue(
            Role.objects.filter(
                id=self.coordinator.id,
            ).exists()
        )


class RegistrationWorkflowIntegrationTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.admin = User.objects.create_superuser(
            email="admin@example.com",
            name="Hospital Admin",
            password="Admin123!Test",
        )

        cls.emergency = Department.objects.create(
            name="Emergency",
            description="Emergency medical services",
        )

        cls.nurse_role = Role.objects.get(
            name="Nurse"
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

        self.register_url = "/api/auth/register/"
        self.login_url = "/api/auth/login/"
        self.pending_url = "/api/auth/registrations/pending/"
        self.csrf_url = "/api/auth/csrf/"

        self.registration_data = {
            "name": "Sara",
            "email": "sara@example.com",
            "password": "SecurePassword123!",
            "requested_department": self.emergency.id,
            "requested_role": self.nurse_role.id,
        }

    # =====================================================
    # Helpers
    # =====================================================

    def get_csrf_token(self):
        response = self.client.get(self.csrf_url)

        self.assertEqual(response.status_code, 200)

        return response.json()["csrf_token"]

    def post_with_csrf(self, url, data=None):
        token = self.get_csrf_token()

        if data is None:
            return self.client.post(
                url,
                HTTP_X_CSRFTOKEN=token,
            )

        return self.client.post(
            url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=token,
        )

    def register_sara(self):
        return self.post_with_csrf(
            self.register_url,
            self.registration_data,
        )

    def login_sara(self):
        return self.post_with_csrf(
            self.login_url,
            {
                "email": self.registration_data["email"],
                "password": self.registration_data["password"],
            },
        )

    # =====================================================
    # 1. Complete registration and approval workflow
    # =====================================================

    def test_complete_registration_approval_workflow(self):
        User = get_user_model()

        # Step 1: Registration options are publicly accessible.

        roles_response = self.client.get("/api/auth/roles/")
        departments_response = self.client.get(
            "/api/auth/departments/"
        )

        self.assertEqual(roles_response.status_code, 200)
        self.assertEqual(departments_response.status_code, 200)

        # Step 2: Sara registers.

        register_response = self.register_sara()

        self.assertEqual(register_response.status_code, 201)

        sara = User.objects.get(
            email=self.registration_data["email"]
        )

        self.assertEqual(sara.approval_status, "pending")
        self.assertFalse(sara.is_active)

        self.assertEqual(
            sara.requested_department,
            self.emergency
        )

        self.assertEqual(
            sara.requested_role,
            self.nurse_role
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=sara
            ).exists()
        )

        # Step 3: Sara cannot log in before approval.

        pending_login_response = self.login_sara()

        self.assertEqual(pending_login_response.status_code, 403)

        # Step 4: Administrator views the pending registration.

        self.client.force_login(self.admin)

        pending_response = self.client.get(self.pending_url)

        self.assertEqual(pending_response.status_code, 200)
        self.assertEqual(len(pending_response.json()), 1)

        pending_data = pending_response.json()[0]

        self.assertEqual(pending_data["id"], sara.id)

        self.assertEqual(
            pending_data["requested_department_name"],
            "Emergency"
        )

        self.assertEqual(
            pending_data["requested_role_name"],
            "Nurse"
        )

        # Step 5: Administrator approves Sara.

        approve_url = (
            f"/api/auth/registrations/{sara.id}/approve/"
        )

        approve_response = self.post_with_csrf(approve_url)

        self.assertEqual(approve_response.status_code, 200)

        # Step 6: Verify account activation.

        sara.refresh_from_db()

        self.assertEqual(sara.approval_status, "approved")
        self.assertTrue(sara.is_active)
        self.assertFalse(sara.is_staff)
        self.assertFalse(sara.is_superuser)

        # Step 7: Verify confirmed department membership.

        memberships = DepartmentMembership.objects.filter(
            user=sara
        )

        self.assertEqual(memberships.count(), 1)

        membership = memberships.get()

        self.assertEqual(
            membership.department,
            self.emergency
        )

        self.assertEqual(
            membership.role,
            self.nurse_role
        )

        # Step 8: Sara disappears from pending registrations.

        pending_response = self.client.get(self.pending_url)

        self.assertEqual(pending_response.status_code, 200)
        self.assertEqual(pending_response.json(), [])

        # Step 9: Sara can now log in.

        self.client.logout()

        approved_login_response = self.login_sara()

        self.assertEqual(
            approved_login_response.status_code,
            200
        )

        self.assertIn("sessionid", self.client.cookies)

        # Step 10: Sara can access her protected profile.

        profile_response = self.client.get("/api/auth/me/")

        self.assertEqual(profile_response.status_code, 200)

    # =====================================================
    # 2. Complete registration and rejection workflow
    # =====================================================

    def test_complete_registration_rejection_workflow(self):
        User = get_user_model()

        # Step 1: Sara registers.

        register_response = self.register_sara()

        self.assertEqual(register_response.status_code, 201)

        sara = User.objects.get(
            email=self.registration_data["email"]
        )

        self.assertEqual(sara.approval_status, "pending")
        self.assertFalse(sara.is_active)

        # Step 2: Administrator rejects the registration.

        self.client.force_login(self.admin)

        reject_url = (
            f"/api/auth/registrations/{sara.id}/reject/"
        )

        reject_response = self.post_with_csrf(reject_url)

        self.assertEqual(reject_response.status_code, 200)

        # Step 3: Account remains inactive.

        sara.refresh_from_db()

        self.assertEqual(sara.approval_status, "rejected")
        self.assertFalse(sara.is_active)

        # Step 4: Requested information remains available.

        self.assertEqual(
            sara.requested_department,
            self.emergency
        )

        self.assertEqual(
            sara.requested_role,
            self.nurse_role
        )

        # Step 5: No confirmed membership exists.

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=sara
            ).exists()
        )

        # Step 6: Sara disappears from pending registrations.

        pending_response = self.client.get(self.pending_url)

        self.assertEqual(pending_response.status_code, 200)
        self.assertEqual(pending_response.json(), [])

        # Step 7: Sara cannot log in.

        self.client.logout()

        login_response = self.login_sara()

        self.assertEqual(login_response.status_code, 403)

        self.assertEqual(
            login_response.json()["error"],
            "Your registration request was rejected."
        )

class DepartmentAdminPermissionTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        # Departments
        cls.emergency = Department.objects.create(
            name="Emergency",
        )

        cls.cardiology = Department.objects.create(
            name="Cardiology",
        )

        # Predefined roles
        cls.administrator_role = Role.objects.get(
            name="Administrator"
        )

        cls.nurse_role = Role.objects.get(
            name="Nurse"
        )

        # Approved department administrator
        cls.admin = User.objects.create_user(
            email="admin@example.com",
            password="StrongTestPassword123!",
            name="Emergency Administrator",
            approval_status="approved",
            is_active=True,
        )

        # Approved nurse
        cls.nurse = User.objects.create_user(
            email="nurse@example.com",
            password="StrongTestPassword123!",
            name="Emergency Nurse",
            approval_status="approved",
            is_active=True,
        )

        # Pending administrator
        cls.pending_admin = User.objects.create_user(
            email="pending@example.com",
            password="StrongTestPassword123!",
            name="Pending Administrator",
            approval_status="pending",
            is_active=True,
        )

        # Rejected administrator
        cls.rejected_admin = User.objects.create_user(
            email="rejected@example.com",
            password="StrongTestPassword123!",
            name="Rejected Administrator",
            approval_status="rejected",
            is_active=True,
        )

        # Inactive administrator
        cls.inactive_admin = User.objects.create_user(
            email="inactive@example.com",
            password="StrongTestPassword123!",
            name="Inactive Administrator",
            approval_status="approved",
            is_active=False,
        )

        # System superuser
        cls.superuser = User.objects.create_superuser(
            email="superuser@example.com",
            password="StrongTestPassword123!",
            name="System Administrator",
        )

        # Department memberships
        DepartmentMembership.objects.create(
            user=cls.admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=cls.nurse,
            department=cls.emergency,
            role=cls.nurse_role,
        )

        DepartmentMembership.objects.create(
            user=cls.pending_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=cls.rejected_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=cls.inactive_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

    # 1. Administrator can manage their own department

    def test_admin_can_manage_own_department(self):
        result = can_manage_department(
            self.admin,
            self.emergency.id
        )

        self.assertTrue(result)

    # 2. Administrator cannot manage another department

    def test_admin_cannot_manage_other_department(self):
        result = can_manage_department(
            self.admin,
            self.cardiology.id
        )

        self.assertFalse(result)

    # 3. Regular nurse cannot manage a department

    def test_nurse_cannot_manage_department(self):
        result = can_manage_department(
            self.nurse,
            self.emergency.id
        )

        self.assertFalse(result)

    # 4. Pending administrator cannot manage a department

    def test_pending_admin_cannot_manage_department(self):
        result = can_manage_department(
            self.pending_admin,
            self.emergency.id
        )

        self.assertFalse(result)

    # 5. Rejected administrator cannot manage a department

    def test_rejected_admin_cannot_manage_department(self):
        result = can_manage_department(
            self.rejected_admin,
            self.emergency.id
        )

        self.assertFalse(result)

    # 6. Inactive administrator cannot manage a department

    def test_inactive_admin_cannot_manage_department(self):
        result = can_manage_department(
            self.inactive_admin,
            self.emergency.id
        )

        self.assertFalse(result)

    # 7. Anonymous user cannot manage a department

    def test_anonymous_user_cannot_manage_department(self):
        anonymous_user = AnonymousUser()

        result = can_manage_department(
            anonymous_user,
            self.emergency.id
        )

        self.assertFalse(result)

    # 8. None cannot manage a department

    def test_none_user_cannot_manage_department(self):
        result = can_manage_department(
            None,
            self.emergency.id
        )

        self.assertFalse(result)

    # 9. Administrator can manage multiple assigned departments

    def test_admin_can_manage_multiple_departments(self):
        DepartmentMembership.objects.create(
            user=self.admin,
            department=self.cardiology,
            role=self.administrator_role,
        )

        self.assertTrue(
            can_manage_department(
                self.admin,
                self.emergency.id
            )
        )

        self.assertTrue(
            can_manage_department(
                self.admin,
                self.cardiology.id
            )
        )

    # 10. System superuser without membership is not a department admin

    def test_superuser_without_membership(self):
        result = can_manage_department(
            self.superuser,
            self.emergency.id
        )

        self.assertFalse(result)

    # 11. Administrator cannot manage a nonexistent department

    def test_admin_cannot_manage_nonexistent_department(self):
        result = can_manage_department(
            self.admin,
            999999
        )

        self.assertFalse(result)

    # 12. Department Administrator does not need Django staff privileges

    def test_department_admin_does_not_require_is_staff(self):
        self.assertFalse(self.admin.is_staff)
        self.assertFalse(self.admin.is_superuser)

        result = can_manage_department(
            self.admin,
            self.emergency.id
        )

        self.assertTrue(result)
    
class DepartmentScopedPendingRegistrationsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.url = "/api/auth/registrations/pending/"

        # Predefined roles
        cls.administrator_role = Role.objects.get(
            name="Administrator"
        )

        cls.nurse_role = Role.objects.get(
            name="Nurse"
        )

        # Departments
        cls.emergency = Department.objects.create(
            name="Emergency"
        )

        cls.cardiology = Department.objects.create(
            name="Cardiology"
        )

        cls.neurology = Department.objects.create(
            name="Neurology"
        )

        cls.oncology = Department.objects.create(
            name="Oncology"
        )

        # Emergency administrator
        cls.emergency_admin = User.objects.create_user(
            email="emergency.admin@example.com",
            password="StrongTestPassword123!",
            name="Emergency Administrator",
            approval_status="approved",
            is_active=True,
        )

        # Cardiology administrator
        cls.cardiology_admin = User.objects.create_user(
            email="cardiology.admin@example.com",
            password="StrongTestPassword123!",
            name="Cardiology Administrator",
            approval_status="approved",
            is_active=True,
        )

        # Administrator of a department with no pending requests
        cls.oncology_admin = User.objects.create_user(
            email="oncology.admin@example.com",
            password="StrongTestPassword123!",
            name="Oncology Administrator",
            approval_status="approved",
            is_active=True,
        )

        # Regular approved staff member
        cls.nurse = User.objects.create_user(
            email="nurse@example.com",
            password="StrongTestPassword123!",
            name="Approved Nurse",
            approval_status="approved",
            is_active=True,
        )

        # Django staff user without Administrator role
        cls.staff_user = User.objects.create_user(
            email="staff@example.com",
            password="StrongTestPassword123!",
            name="Django Staff Member",
            approval_status="approved",
            is_active=True,
            is_staff=True,
        )

        # Pending user with Administrator membership
        cls.pending_admin = User.objects.create_user(
            email="pending.admin@example.com",
            password="StrongTestPassword123!",
            name="Pending Administrator",
            approval_status="pending",
            is_active=True,
        )

        # System superuser
        cls.superuser = User.objects.create_superuser(
            email="superuser@example.com",
            password="StrongTestPassword123!",
            name="System Administrator",
        )

        # Department administrator memberships
        DepartmentMembership.objects.create(
            user=cls.emergency_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=cls.cardiology_admin,
            department=cls.cardiology,
            role=cls.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=cls.oncology_admin,
            department=cls.oncology,
            role=cls.administrator_role,
        )

        DepartmentMembership.objects.create(
            user=cls.pending_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

        # Regular nurse membership
        DepartmentMembership.objects.create(
            user=cls.nurse,
            department=cls.emergency,
            role=cls.nurse_role,
        )

        # Pending registrations
        cls.pending_emergency_1 = User.objects.create_user(
            email="pending.emergency1@example.com",
            password="StrongTestPassword123!",
            name="Emergency Applicant 1",
            requested_department=cls.emergency,
            requested_role=cls.nurse_role,
        )

        cls.pending_emergency_2 = User.objects.create_user(
            email="pending.emergency2@example.com",
            password="StrongTestPassword123!",
            name="Emergency Applicant 2",
            requested_department=cls.emergency,
            requested_role=cls.nurse_role,
        )

        cls.pending_cardiology = User.objects.create_user(
            email="pending.cardiology@example.com",
            password="StrongTestPassword123!",
            name="Cardiology Applicant",
            requested_department=cls.cardiology,
            requested_role=cls.nurse_role,
        )

        cls.pending_neurology = User.objects.create_user(
            email="pending.neurology@example.com",
            password="StrongTestPassword123!",
            name="Neurology Applicant",
            requested_department=cls.neurology,
            requested_role=cls.nurse_role,
        )

        # Approved applicant: must not appear in pending list
        cls.approved_applicant = User.objects.create_user(
            email="approved.applicant@example.com",
            password="StrongTestPassword123!",
            name="Approved Applicant",
            requested_department=cls.emergency,
            requested_role=cls.nurse_role,
            approval_status="approved",
            is_active=True,
        )

        # Rejected applicant: must not appear in pending list
        cls.rejected_applicant = User.objects.create_user(
            email="rejected.applicant@example.com",
            password="StrongTestPassword123!",
            name="Rejected Applicant",
            requested_department=cls.emergency,
            requested_role=cls.nurse_role,
            approval_status="rejected",
            is_active=False,
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    # Helper: extract returned user IDs
    def response_ids(self, response):
        data = response.json()
        ids = set()

        index = 0

        while index < len(data):
            ids.add(data[index]["id"])
            index += 1

        return ids

    # =====================================================
    # Department-scoped access
    # =====================================================

    def test_emergency_admin_sees_only_emergency_requests(self):
        self.client.force_login(self.emergency_admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        expected_ids = {
            self.pending_emergency_1.id,
            self.pending_emergency_2.id,
        }

        self.assertEqual(
            self.response_ids(response),
            expected_ids,
        )

    def test_cardiology_admin_sees_only_cardiology_requests(self):
        self.client.force_login(self.cardiology_admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            self.response_ids(response),
            {self.pending_cardiology.id},
        )

    def test_admin_can_see_multiple_managed_departments(self):
        DepartmentMembership.objects.create(
            user=self.emergency_admin,
            department=self.cardiology,
            role=self.administrator_role,
        )

        self.client.force_login(self.emergency_admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        expected_ids = {
            self.pending_emergency_1.id,
            self.pending_emergency_2.id,
            self.pending_cardiology.id,
        }

        self.assertEqual(
            self.response_ids(response),
            expected_ids,
        )

    def test_admin_with_no_pending_requests_gets_empty_list(self):
        self.client.force_login(self.oncology_admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    # =====================================================
    # System superuser
    # =====================================================

    def test_superuser_sees_all_pending_registrations(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        expected_ids = {
            self.pending_emergency_1.id,
            self.pending_emergency_2.id,
            self.pending_cardiology.id,
            self.pending_neurology.id,
            self.pending_admin.id,
        }

        self.assertEqual(
            self.response_ids(response),
            expected_ids,
        )

    # =====================================================
    # Unauthorized access
    # =====================================================

    def test_regular_nurse_cannot_access_pending_registrations(self):
        self.client.force_login(self.nurse)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            response.json()["message"],
            "Administrator access required.",
        )

    def test_is_staff_alone_does_not_grant_access(self):
        self.client.force_login(self.staff_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            response.json()["message"],
            "Administrator access required.",
        )

    def test_unauthenticated_user_cannot_access(self):
        response = self.client.get(self.url)

        self.assertIn(response.status_code, [401, 403])

    def test_pending_administrator_cannot_access(self):
        self.client.force_login(self.pending_admin)

        response = self.client.get(self.url)

        self.assertIn(response.status_code, [401, 403])

    # =====================================================
    # Response content
    # =====================================================

    def test_pending_list_excludes_approved_and_rejected_users(self):
        self.client.force_login(self.superuser)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        returned_ids = self.response_ids(response)

        self.assertNotIn(
            self.approved_applicant.id,
            returned_ids,
        )

        self.assertNotIn(
            self.rejected_applicant.id,
            returned_ids,
        )

    def test_department_admin_does_not_need_is_staff(self):
        self.assertFalse(self.emergency_admin.is_staff)
        self.assertFalse(self.emergency_admin.is_superuser)

        self.client.force_login(self.emergency_admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

    def test_response_contains_requested_department_information(self):
        self.client.force_login(self.emergency_admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(len(data), 2)

        index = 0

        while index < len(data):
            self.assertEqual(
                data[index]["requested_department"],
                self.emergency.id,
            )

            self.assertEqual(
                data[index]["requested_department_name"],
                "Emergency",
            )

            index += 1

class DepartmentMembershipAuthorizationTests(APITestCase):
    """Test department membership permissions and clinical role protection."""

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.administrator_role = Role.objects.get(
            name="Administrator"
        )

        cls.nurse_role = Role.objects.get(
            name="Nurse"
        )

        cls.doctor_role = Role.objects.get(
            name="Doctor"
        )

        cls.superuser = User.objects.create_superuser(
            email="membership.superuser@example.com",
            name="System Administrator",
            password="StrongTestPassword123!",
        )

        cls.emergency_admin = User.objects.create_user(
            email="membership.emergency.admin@example.com",
            name="Emergency Administrator",
            password="StrongTestPassword123!",
            requested_role=cls.doctor_role,
            approval_status="approved",
            is_active=True,
        )

        cls.cardiology_admin = User.objects.create_user(
            email="membership.cardiology.admin@example.com",
            name="Cardiology Administrator",
            password="StrongTestPassword123!",
            requested_role=cls.doctor_role,
            approval_status="approved",
            is_active=True,
        )

        cls.staff = User.objects.create_user(
            email="membership.staff@example.com",
            name="Assigned Nurse",
            password="StrongTestPassword123!",
            requested_role=cls.nurse_role,
            approval_status="approved",
            is_active=True,
        )

        cls.new_staff = User.objects.create_user(
            email="membership.newstaff@example.com",
            name="New Nurse",
            password="StrongTestPassword123!",
            requested_role=cls.nurse_role,
            approval_status="approved",
            is_active=True,
        )

        cls.emergency = Department.objects.create(
            name="Emergency"
        )

        cls.cardiology = Department.objects.create(
            name="Cardiology"
        )

        cls.emergency_administrator_membership = (
            DepartmentMembership.objects.create(
                user=cls.emergency_admin,
                department=cls.emergency,
                role=cls.administrator_role,
            )
        )

        cls.cardiology_administrator_membership = (
            DepartmentMembership.objects.create(
                user=cls.cardiology_admin,
                department=cls.cardiology,
                role=cls.administrator_role,
            )
        )

        cls.nurse_membership = DepartmentMembership.objects.create(
            user=cls.staff,
            department=cls.emergency,
            role=cls.nurse_role,
        )

        cls.list_url = reverse("membership-list-create")

        cls.nurse_url = reverse(
            "membership-detail",
            kwargs={"membership_id": cls.nurse_membership.id},
        )

        cls.administrator_url = reverse(
            "membership-detail",
            kwargs={
                "membership_id": cls.emergency_administrator_membership.id
            },
        )

    def test_department_administrator_can_add_staff_to_own_department(self):

        self.client.force_authenticate(
            user=self.emergency_admin
        )

        response = self.client.post(
            self.list_url,
            {
                "user": self.new_staff.id,
                "department": self.emergency.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)

        membership = DepartmentMembership.objects.get(
            user=self.new_staff,
            department=self.emergency,
        )

        self.assertEqual(
            membership.role,
            self.nurse_role,
        )

        self.new_staff.refresh_from_db()

        self.assertEqual(
            self.new_staff.requested_role,
            self.nurse_role,
        )

    def test_department_administrator_cannot_add_to_another_department(self):

        self.client.force_authenticate(
            user=self.emergency_admin
        )

        response = self.client.post(
            self.list_url,
            {
                "user": self.new_staff.id,
                "department": self.cardiology.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.new_staff,
                department=self.cardiology,
            ).exists()
        )

    def test_inactive_department_cannot_accept_new_memberships(self):

        self.emergency.is_active = False

        self.emergency.save(
            update_fields=["is_active"]
        )

        self.client.force_authenticate(
            user=self.superuser
        )

        response = self.client.post(
            self.list_url,
            {
                "user": self.new_staff.id,
                "department": self.emergency.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 409)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.new_staff,
                department=self.emergency,
            ).exists()
        )

    def test_cannot_assign_administrator_through_membership_creation(self):

        self.client.force_authenticate(
            user=self.superuser
        )

        response = self.client.post(
            self.list_url,
            {
                "user": self.new_staff.id,
                "department": self.emergency.id,
                "role": self.administrator_role.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        self.assertIn(
            "role",
            response.data,
        )

        self.assertFalse(
            DepartmentMembership.objects.filter(
                user=self.new_staff,
                department=self.emergency,
            ).exists()
        )

        self.assertEqual(
            DepartmentMembership.objects.filter(
                department=self.emergency,
                role=self.administrator_role,
            ).count(),
            1,
        )

    def test_department_administrator_cannot_change_clinical_role(self):

        self.client.force_authenticate(
            user=self.emergency_admin
        )

        response = self.client.patch(
            self.nurse_url,
            {"role": self.doctor_role.id},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

        self.nurse_membership.refresh_from_db()

        self.assertEqual(
            self.nurse_membership.role,
            self.nurse_role,
        )

    def test_department_administrator_cannot_remove_another_department_member(self):

        self.client.force_authenticate(
            user=self.emergency_admin
        )

        response = self.client.delete(
            reverse(
                "membership-detail",
                kwargs={
                    "membership_id": (
                        self.cardiology_administrator_membership.id
                    )
                },
            )
        )

        self.assertEqual(response.status_code, 403)

        self.assertTrue(
            DepartmentMembership.objects.filter(
                pk=self.cardiology_administrator_membership.id
            ).exists()
        )

    def test_cannot_demote_only_administrator(self):

        self.client.force_authenticate(
            user=self.superuser
        )

        response = self.client.patch(
            self.administrator_url,
            {"role": self.nurse_role.id},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

        self.emergency_administrator_membership.refresh_from_db()

        self.assertEqual(
            self.emergency_administrator_membership.role,
            self.administrator_role,
        )

    def test_cannot_promote_nurse_through_patch(self):

        self.client.force_authenticate(
            user=self.superuser
        )

        response = self.client.patch(
            self.nurse_url,
            {"role": self.administrator_role.id},
            format="json",
        )

        self.assertEqual(response.status_code, 405)

        self.nurse_membership.refresh_from_db()

        self.assertEqual(
            self.nurse_membership.role,
            self.nurse_role,
        )

    def test_department_administrator_can_remove_own_nurse(self):

        self.client.force_authenticate(
            user=self.emergency_admin
        )

        response = self.client.delete(
            self.nurse_url
        )

        self.assertEqual(response.status_code, 204)

        self.assertFalse(
            DepartmentMembership.objects.filter(
                pk=self.nurse_membership.id
            ).exists()
        )

        self.assertTrue(
            get_user_model().objects.filter(
                pk=self.staff.id
            ).exists()
        )

    def test_department_administrator_cannot_delete_other_department_member(self):

        self.client.force_authenticate(
            user=self.emergency_admin
        )

        response = self.client.delete(
            reverse(
                "membership-detail",
                kwargs={
                    "membership_id": (
                        self.cardiology_administrator_membership.id
                    )
                },
            )
        )

        self.assertEqual(response.status_code, 403)

        self.assertTrue(
            DepartmentMembership.objects.filter(
                pk=self.cardiology_administrator_membership.id
            ).exists()
        )

    def test_cannot_delete_only_administrator(self):

        self.client.force_authenticate(
            user=self.superuser
        )

        response = self.client.delete(
            self.administrator_url
        )

        self.assertEqual(response.status_code, 409)

        self.assertTrue(
            DepartmentMembership.objects.filter(
                pk=self.emergency_administrator_membership.id
            ).exists()
        )

    def test_inactive_department_memberships_cannot_be_edited_or_deleted(self):

        self.emergency.is_active = False

        self.emergency.save(
            update_fields=["is_active"]
        )

        self.client.force_authenticate(
            user=self.superuser
        )

        patch_response = self.client.patch(
            self.nurse_url,
            {"role": self.doctor_role.id},
            format="json",
        )

        self.assertEqual(
            patch_response.status_code,
            405,
        )

        delete_response = self.client.delete(
            self.nurse_url
        )

        self.assertEqual(
            delete_response.status_code,
            409,
        )

        self.nurse_membership.refresh_from_db()

        self.assertEqual(
            self.nurse_membership.role,
            self.nurse_role,
        )

    def test_administrator_of_inactive_department_cannot_manage_members(self):

        self.emergency.is_active = False

        self.emergency.save(
            update_fields=["is_active"]
        )

        self.client.force_authenticate(
            user=self.emergency_admin
        )

        response = self.client.delete(
            self.nurse_url
        )

        self.assertEqual(response.status_code, 403)

        self.assertTrue(
            DepartmentMembership.objects.filter(
                pk=self.nurse_membership.id
            ).exists()
        )

class TransferDepartmentAdministratorTests(APITestCase):
    """Transfer preserves the user account and exactly one Administrator."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.superuser = User.objects.create_superuser(
            email="transfer.superuser@example.com",
            name="Hospital Superuser",
            password="StrongTestPassword123!",
        )
        cls.current_admin = User.objects.create_user(
            email="transfer.current@example.com",
            name="Current Administrator",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )
        cls.other_admin = User.objects.create_user(
            email="transfer.other@example.com",
            name="Other Department Administrator",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )
        cls.successor = User.objects.create_user(
            email="transfer.successor@example.com",
            name="New Administrator",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=True,
        )
        cls.pending_successor = User.objects.create_user(
            email="transfer.pending@example.com",
            name="Pending Successor",
            password="StrongTestPassword123!",
            approval_status="pending",
            is_active=False,
        )
        cls.inactive_successor = User.objects.create_user(
            email="transfer.inactive@example.com",
            name="Inactive Successor",
            password="StrongTestPassword123!",
            approval_status="approved",
            is_active=False,
        )
        cls.emergency = Department.objects.create(name="Emergency")
        cls.cardiology = Department.objects.create(name="Cardiology")
        cls.administrator_role = Role.objects.get(name="Administrator")
        cls.nurse_role = Role.objects.get(name="Nurse")
        cls.doctor_role = Role.objects.get(name="Doctor")

        cls.current_admin.requested_role = cls.doctor_role
        cls.current_admin.save(update_fields=["requested_role"])

        cls.successor.requested_role = cls.nurse_role
        cls.successor.save(update_fields=["requested_role"])
        cls.current_membership = DepartmentMembership.objects.create(
            user=cls.current_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )
        cls.other_membership = DepartmentMembership.objects.create(
            user=cls.other_admin,
            department=cls.cardiology,
            role=cls.administrator_role,
        )
        cls.url = reverse(
            "transfer-department-administrator",
            kwargs={"department_id": cls.emergency.id},
        )

    def setUp(self):
        self.client.force_authenticate(user=self.superuser)

    def test_superuser_can_transfer_to_new_department_member(self):

        response = self.client.post(
            self.url,
            {"new_administrator": self.successor.id},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        # The previous Administrator keeps their membership.
        self.current_membership.refresh_from_db()

        self.assertEqual(
            self.current_membership.role,
            self.doctor_role,
        )

        self.assertEqual(
            self.current_membership.user_id,
            self.current_admin.id,
        )

        # The previous Administrator's user account still exists.
        self.assertTrue(
            get_user_model().objects.filter(
                pk=self.current_admin.id
            ).exists()
        )

        # The successor becomes the department's Administrator.
        self.assertTrue(
            DepartmentMembership.objects.filter(
                user=self.successor,
                department=self.emergency,
                role=self.administrator_role,
            ).exists()
        )

        # The successor's original profession remains Nurse.
        self.successor.refresh_from_db()

        self.assertEqual(
            self.successor.requested_role,
            self.nurse_role,
        )

        # The department still has exactly one Administrator.
        self.assertEqual(
            DepartmentMembership.objects.filter(
                department=self.emergency,
                role=self.administrator_role,
            ).count(),
            1,
        )

    def test_transfer_promotes_existing_department_member(self):
        existing_membership = DepartmentMembership.objects.create(
            user=self.successor,
            department=self.emergency,
            role=self.nurse_role,
        )
        response = self.client.post(
            self.url,
            {"new_administrator": self.successor.id},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        existing_membership.refresh_from_db()
        self.assertEqual(existing_membership.role_id, self.administrator_role.id)
        self.assertEqual(
            DepartmentMembership.objects.filter(
                user=self.successor, department=self.emergency
            ).count(),
            1,
        )

    def test_current_department_administrator_can_transfer(self):

        self.client.force_authenticate(
            user=self.current_admin
        )

        original_membership_id = self.current_membership.id

        response = self.client.post(
            self.url,
            {"new_administrator": self.successor.id},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        # The previous Administrator's membership is preserved.
        self.current_membership.refresh_from_db()

        self.assertEqual(
            self.current_membership.id,
            original_membership_id,
        )

        # Their original Doctor role is restored.
        self.assertEqual(
            self.current_membership.role,
            self.doctor_role,
        )

        # The successor becomes Administrator.
        successor_membership = DepartmentMembership.objects.get(
            user=self.successor,
            department=self.emergency,
        )

        self.assertEqual(
            successor_membership.role,
            self.administrator_role,
        )

        # Exactly one Administrator remains in the department.
        self.assertEqual(
            DepartmentMembership.objects.filter(
                department=self.emergency,
                role=self.administrator_role,
            ).count(),
            1,
        )

    def test_other_department_administrator_cannot_transfer(self):
        self.client.force_authenticate(user=self.other_admin)
        response = self.client.post(
            self.url,
            {"new_administrator": self.successor.id},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            DepartmentMembership.objects.filter(pk=self.current_membership.id).exists()
        )

    def test_transfer_to_current_administrator_is_rejected(self):
        response = self.client.post(
            self.url,
            {"new_administrator": self.current_admin.id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_transfer_of_inactive_department_is_rejected(self):
        self.emergency.is_active = False
        self.emergency.save(update_fields=["is_active"])
        response = self.client.post(
            self.url,
            {"new_administrator": self.successor.id},
            format="json",
        )
        self.assertEqual(response.status_code, 409)

    def test_transfer_without_current_administrator_is_rejected(self):
        self.current_membership.delete()
        response = self.client.post(
            self.url,
            {"new_administrator": self.successor.id},
            format="json",
        )
        self.assertEqual(response.status_code, 409)

    def test_pending_successor_is_rejected(self):
        response = self.client.post(
            self.url,
            {"new_administrator": self.pending_successor.id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_inactive_successor_is_rejected(self):
        response = self.client.post(
            self.url,
            {"new_administrator": self.inactive_successor.id},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_successor_is_rejected(self):
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_get_method_is_not_allowed(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)

    def test_transfer_without_csrf_token_is_rejected(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.superuser)
        response = client.post(
            self.url,
            {"new_administrator": self.successor.id},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_transfer_with_valid_csrf_token_succeeds(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.superuser)
        client.get(reverse("csrf"))
        response = client.post(
            self.url,
            {"new_administrator": self.successor.id},
            format="json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 200)


class DepartmentAdministratorDeactivationGuardTests(APITestCase):
    """An Administrator must transfer their membership before deactivation."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.superuser = User.objects.create_superuser(
            email="staffguard.superuser@example.com",
            name="Hospital Superuser",
            password="StrongTestPassword123!",
        )
        cls.department_admin = User.objects.create_user(
            email="staffguard.manager@example.com",
            name="Department Administrator",
            password="StrongTestPassword123!",
            is_active=True,
            approval_status="approved",
        )
        cls.successor = User.objects.create_user(
            email="staffguard.successor@example.com",
            name="Successor",
            password="StrongTestPassword123!",
            is_active=True,
            approval_status="approved",
        )
        cls.department = Department.objects.create(name="Emergency")
        cls.administrator_role = Role.objects.get(name="Administrator")
        cls.department_admin.requested_role = Role.objects.get(name="Doctor")
        cls.department_admin.save(update_fields=["requested_role"])

        cls.successor.requested_role = Role.objects.get(name="Nurse")
        cls.successor.save(update_fields=["requested_role"])
        cls.membership = DepartmentMembership.objects.create(
            user=cls.department_admin,
            department=cls.department,
            role=cls.administrator_role,
        )
        cls.deactivate_url = reverse(
            "admin-staff-deactivate",
            kwargs={"user_id": cls.department_admin.id},
        )
        cls.transfer_url = reverse(
            "transfer-department-administrator",
            kwargs={"department_id": cls.department.id},
        )

    def setUp(self):
        self.client.force_authenticate(user=self.superuser)

    def test_cannot_deactivate_current_department_administrator(self):
        response = self.client.post(self.deactivate_url)
        self.assertEqual(response.status_code, 409)
        self.assertIn("Transfer administration first", response.data["message"])
        self.department_admin.refresh_from_db()
        self.assertTrue(self.department_admin.is_active)

    def test_cannot_deactivate_administrator_of_inactive_department(self):
        self.department.is_active = False
        self.department.save(update_fields=["is_active"])
        response = self.client.post(self.deactivate_url)
        self.assertEqual(response.status_code, 409)
        self.department_admin.refresh_from_db()
        self.assertTrue(self.department_admin.is_active)

    def test_former_administrator_can_be_deactivated_after_transfer(self):
        transfer = self.client.post(
            self.transfer_url,
            {"new_administrator": self.successor.id},
            format="json",
        )
        self.assertEqual(transfer.status_code, 200)
        response = self.client.post(self.deactivate_url)
        self.assertEqual(response.status_code, 200)
        self.department_admin.refresh_from_db()
        self.assertFalse(self.department_admin.is_active)
        self.assertTrue(
            DepartmentMembership.objects.filter(
                user=self.successor,
                department=self.department,
                role=self.administrator_role,
            ).exists()
        )


class RegistrationLifecycleGuardTests(APITestCase):
    """Approval and rejection respect department and role restrictions."""

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.superuser = User.objects.create_superuser(
            email="registrationguard.superuser@example.com",
            name="Hospital Superuser",
            password="StrongTestPassword123!",
        )
        cls.department_admin = User.objects.create_user(
            email="registrationguard.admin@example.com",
            name="Emergency Administrator",
            password="StrongTestPassword123!",
            is_active=True,
            approval_status="approved",
        )
        cls.emergency = Department.objects.create(name="Emergency")
        cls.cardiology = Department.objects.create(name="Cardiology")
        cls.nurse_role = Role.objects.get(name="Nurse")
        cls.administrator_role = Role.objects.get(name="Administrator")
        cls.administrator_membership = DepartmentMembership.objects.create(
            user=cls.department_admin,
            department=cls.emergency,
            role=cls.administrator_role,
        )

    def setUp(self):
        self.client.force_authenticate(user=self.superuser)

    def create_pending_user(self, department=None, role=None):
        User = get_user_model()
        return User.objects.create_user(
            email="registrationguard.pending@example.com",
            name="Pending Nurse",
            password="StrongTestPassword123!",
            is_active=False,
            approval_status="pending",
            requested_department=self.emergency if department is None else department,
            requested_role=self.nurse_role if role is None else role,
        )

    def test_cannot_approve_registration_for_inactive_department(self):
        pending = self.create_pending_user()
        self.emergency.is_active = False
        self.emergency.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("approve-registration", kwargs={"user_id": pending.id})
        )
        self.assertEqual(response.status_code, 409)
        pending.refresh_from_db()
        self.assertEqual(pending.approval_status, "pending")
        self.assertFalse(DepartmentMembership.objects.filter(user=pending).exists())

    def test_cannot_approve_request_for_administrator_role(self):
        pending = self.create_pending_user(role=self.administrator_role)
        response = self.client.post(
            reverse("approve-registration", kwargs={"user_id": pending.id})
        )
        self.assertEqual(response.status_code, 403)
        pending.refresh_from_db()
        self.assertEqual(pending.approval_status, "pending")

    def test_cannot_approve_pending_user_with_existing_membership(self):
        pending = self.create_pending_user()
        DepartmentMembership.objects.create(
            user=pending,
            department=self.emergency,
            role=self.nurse_role,
        )
        response = self.client.post(
            reverse("approve-registration", kwargs={"user_id": pending.id})
        )
        self.assertEqual(response.status_code, 409)
        pending.refresh_from_db()
        self.assertEqual(pending.approval_status, "pending")

    def test_department_admin_cannot_approve_other_department_registration(self):
        pending = self.create_pending_user(department=self.cardiology)
        self.client.force_authenticate(user=self.department_admin)
        response = self.client.post(
            reverse("approve-registration", kwargs={"user_id": pending.id})
        )
        self.assertEqual(response.status_code, 403)
        pending.refresh_from_db()
        self.assertEqual(pending.approval_status, "pending")

    def test_superuser_can_reject_registration_for_inactive_department(self):
        pending = self.create_pending_user()
        self.emergency.is_active = False
        self.emergency.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("reject-registration", kwargs={"user_id": pending.id})
        )
        self.assertEqual(response.status_code, 200)
        pending.refresh_from_db()
        self.assertEqual(pending.approval_status, "rejected")

    def test_inactive_department_administrator_cannot_reject(self):
        pending = self.create_pending_user()
        self.emergency.is_active = False
        self.emergency.save(update_fields=["is_active"])
        self.client.force_authenticate(user=self.department_admin)
        response = self.client.post(
            reverse("reject-registration", kwargs={"user_id": pending.id})
        )
        self.assertEqual(response.status_code, 403)
        pending.refresh_from_db()
        self.assertEqual(pending.approval_status, "pending")

class TaskPermissionHelperTests(TestCase):

    def setUp(self):
        User = get_user_model()

        self.department = Department.objects.create(
            name="Cardiology",
            is_active=True,
            accepts_new_tasks=True
        )

        self.paused_department = Department.objects.create(
            name="Emergency",
            is_active=True,
            accepts_new_tasks=False
        )

        self.inactive_department = Department.objects.create(
            name="Radiology",
            is_active=False,
            accepts_new_tasks=True
        )

        self.nurse_role = Role.objects.get(name="Nurse")
        self.doctor_role = Role.objects.get(name="Doctor")
        self.administrator_role = Role.objects.get(
            name="Administrator"
        )

        self.user = User.objects.create_user(
            email="fatima@example.com",
            name="Fatima",
            password="StrongPassword123!",
            is_active=True,
            approval_status="approved"
        )

        self.membership = DepartmentMembership.objects.create(
            user=self.user,
            department=self.department,
            role=self.nurse_role
        )

    # ==========================================
    # Task participation tests
    # ==========================================

    def test_approved_nurse_can_participate(self):
        self.assertTrue(
            can_participate_in_tasks(self.user)
        )

    def test_approved_doctor_can_participate(self):
        self.membership.role = self.doctor_role
        self.membership.save(update_fields=["role"])

        self.assertTrue(
            can_participate_in_tasks(self.user)
        )

    def test_administrator_can_participate(self):
        self.membership.role = self.administrator_role
        self.membership.save(update_fields=["role"])

        self.assertTrue(
            can_participate_in_tasks(self.user)
        )

    def test_pending_user_cannot_participate(self):
        self.user.approval_status = "pending"
        self.user.save(update_fields=["approval_status"])

        self.assertFalse(
            can_participate_in_tasks(self.user)
        )

    def test_inactive_user_cannot_participate(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        self.assertFalse(
            can_participate_in_tasks(self.user)
        )

    def test_user_without_membership_cannot_participate(self):
        self.membership.delete()

        self.assertFalse(
            can_participate_in_tasks(self.user)
        )

    def test_inactive_department_membership_cannot_participate(self):
        self.membership.department = self.inactive_department
        self.membership.save(update_fields=["department"])

        self.assertFalse(
            can_participate_in_tasks(self.user)
        )

    def test_anonymous_user_cannot_participate(self):
        self.assertFalse(
            can_participate_in_tasks(AnonymousUser())
        )

    def test_none_user_cannot_participate(self):
        self.assertFalse(
            can_participate_in_tasks(None)
        )

    # ==========================================
    # Department task acceptance tests
    # ==========================================

    def test_active_department_accepts_tasks(self):
        self.assertTrue(
            can_receive_new_tasks(self.department.id)
        )

    def test_paused_department_rejects_new_tasks(self):
        self.assertFalse(
            can_receive_new_tasks(self.paused_department.id)
        )

    def test_inactive_department_rejects_new_tasks(self):
        self.assertFalse(
            can_receive_new_tasks(self.inactive_department.id)
        )

    def test_nonexistent_department_rejects_new_tasks(self):
        self.assertFalse(
            can_receive_new_tasks(999999)
        )

    def test_resumed_department_accepts_new_tasks(self):
        self.paused_department.accepts_new_tasks = True
        self.paused_department.save(
            update_fields=["accepts_new_tasks"]
        )

        self.assertTrue(
            can_receive_new_tasks(self.paused_department.id)
        )