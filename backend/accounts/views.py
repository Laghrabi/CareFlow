import logging

from rest_framework.views import APIView
from django.contrib.auth import authenticate, login, logout, get_user_model
from rest_framework.response import Response
from rest_framework import status
from django.views.decorators.csrf import csrf_protect
from django.utils.decorators import method_decorator
from django.middleware.csrf import get_token
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from django.db.models import Prefetch, prefetch_related_objects
from django.db.models.deletion import Collector, ProtectedError, RestrictedError
from rest_framework.permissions import IsAuthenticated, AllowAny
from django.shortcuts import get_object_or_404
from django.db import IntegrityError, transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from .models import User
from organizations.models import Department, DepartmentMembership
from .permissions import (
    IsApprovedUser,
    _active_admin_memberships,
    can_manage_department,
    can_edit_staff,
    can_delete_staff_accounts,
    is_active_approved_user,
    can_view_inactive_staff,
)
from .serializers import (
    RegisterSerializer,
    PendingRegistrationSerializer,
    UserProfileSerializer,
    UpdateProfileSerializer,
    StaffListSerializer,
    AdminStaffListSerializer,
    AdminStaffEditSerializer,
    StaffDetailsSerializer,
    CurrentUserSerializer,
)
from collaboration.services.events import handle_event
from collaboration.websocket_security import disconnect_user_websockets
from workflow.models import Task

logger = logging.getLogger(__name__)


def _staff_details_queryset():
    """
    Retrieve users with their registered profession
    and department membership information.
    """

    return User.objects.select_related(
        "requested_role"
    ).prefetch_related(
        Prefetch(
            "departmentmembership_set",
            queryset=DepartmentMembership.objects.select_related(
                "department",
                "role",
            )
        )
    )

def _save_user(serializer):
    """
    Save user information and handle duplicate email conflicts.
    """
    try:
        with transaction.atomic():
            return serializer.save()

    except IntegrityError as exc:
        database_error = exc.__cause__

        diagnostics = getattr(database_error, "diag", None)
        constraint_name = getattr(diagnostics, "constraint_name", None)

        if (
            getattr(database_error, "sqlstate", None) == "23505"
            and constraint_name == "accounts_user_email_key"
        ):
            raise ValidationError({
                "email": [
                    "A user with this email already exists."
                ]
            }) from exc

        raise

@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        if not isinstance(request.data, dict):
            return Response(
                {"error": "Invalid request data."},
                status=status.HTTP_400_BAD_REQUEST
            )

        email = request.data.get("email")
        password = request.data.get("password")

        if not isinstance(email, str) or not isinstance(password, str):
            return Response(
                {"error": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED
            )

        email = get_user_model().objects.normalize_email(email.strip())
        authenticated_user = authenticate(
            request,
            email=email,
            password=password
        )

        user = authenticated_user

        if user is None:
            User = get_user_model()
            user = User.objects.filter(email=email).first()

            if user is None or not user.check_password(password):
                return Response(
                    {"error": "Invalid email or password."},
                    status=status.HTTP_401_UNAUTHORIZED
                )

        if user.approval_status == "pending":
            return Response(
                {"error": "Your account is awaiting administrator approval."},
                status=status.HTTP_403_FORBIDDEN
            )

        if user.approval_status == "rejected":
            return Response(
                {"error": "Your registration request was rejected."},
                status=status.HTTP_403_FORBIDDEN
            )

        if user.approval_status != "approved":
            return Response(
                {"error": "Your account is not approved."},
                status=status.HTTP_403_FORBIDDEN
            )

        if not user.is_active:
            return Response(
                {"error": "Your account is disabled."},
                status=status.HTTP_403_FORBIDDEN
            )

        if authenticated_user is None:
            return Response(
                {"error": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED
            )

        login(request, authenticated_user)

        return Response(
            {"message": "Login successful."},
            status=status.HTTP_200_OK
        )

@method_decorator(csrf_protect, name="dispatch")
class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        logout(request)

        return Response(
            data={"message": "Logout successful"},
            status=status.HTTP_200_OK
        )

@method_decorator(csrf_protect, name="dispatch")
class MeView(APIView):
    permission_classes = [IsApprovedUser]

    def get(self, request):
        user = _staff_details_queryset().get(
            pk=request.user.pk
        )

        serializer = CurrentUserSerializer(
            user,
            context={"request": request},
        )

        return Response(serializer.data)

    def patch(self, request):
        with transaction.atomic():
            # Serialize profile writes with deletion so a stale instance cannot be saved.
            user = User.objects.select_for_update().filter(pk=request.user.pk).first()
            if not is_active_approved_user(user):
                raise PermissionDenied()
            serializer = UpdateProfileSerializer(user, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            _save_user(serializer)

            user = _staff_details_queryset().get(pk=user.pk)
            profile_serializer = CurrentUserSerializer(user, context={"request": request})
            return Response(profile_serializer.data)

@method_decorator(csrf_protect, name="dispatch")
class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        department = serializer.validated_data["requested_department"]
        with transaction.atomic():
            user = _save_user(serializer)
            administrators = list(
                DepartmentMembership.objects.filter(
                    department=department,
                    department__is_active=True,
                    role__name="Administrator",
                    user__is_active=True,
                    user__approval_status="approved",
                ).select_related("user")[:2]
            )
            if len(administrators) == 1:
                handle_event(
                    event_type="registration.requested",
                    recipient=administrators[0].user,
                    department_name=department.name,
                )
            elif administrators:
                logger.warning(
                    "Multiple eligible administrators for department %s; "
                    "registration notification skipped.",
                    department.pk,
                )

        return Response(
            data={
                "message": "Registration successful. Awaiting administrator approval.",
                "id": user.id
            },
            status=status.HTTP_201_CREATED
        )

class PendingRegistrationsView(APIView):

    permission_classes = [IsApprovedUser]

    def get(self, request):

        pending_users = User.objects.filter(
            approval_status="pending"
        )

        if not request.user.is_superuser:

            admin_departments = _active_admin_memberships(request.user).values_list(
                "department_id", flat=True
            )

            if not admin_departments.exists():
                return Response(
                    data={"message": "Administrator access required."},
                    status=status.HTTP_403_FORBIDDEN
                )

            pending_users = pending_users.filter(
                requested_department_id__in=admin_departments
            )

        pending_users = pending_users.select_related(
            "requested_department",
            "requested_role"
        )

        serializer = PendingRegistrationSerializer(
            pending_users,
            many=True
        )

        return Response(
            data=serializer.data,
            status=status.HTTP_200_OK
        )

def _lock_registration_user(user_id):
    """
    Lock the requested department before locking
    the registration user.
    """
    registration = get_object_or_404(
        User,
        id=user_id
    )

    department = None

    if registration.requested_department_id is not None:
        department = get_object_or_404(
            Department.objects.select_for_update(),
            id=registration.requested_department_id
        )

    user = get_object_or_404(
        User.objects.select_for_update(),
        id=user_id,
        requested_department_id=registration.requested_department_id
    )

    return user, department

def _lock_managed_departments(user):
    """
    Lock departments that grant administrative
    authority to the requesting user.
    """
    department_ids = _active_admin_memberships(user).values_list(
        "department_id", flat=True
    )

    return list(
        Department.objects.select_for_update()
        .filter(id__in=department_ids)
        .order_by("id")
        .values_list("id", flat=True)
    )

def _locked_active_admin_memberships(user):
    # Check membership again after taking the department locks.
    locked_ids = _lock_managed_departments(user)
    return _active_admin_memberships(user, department_id__in=locked_ids)


@method_decorator(csrf_protect, name="dispatch")
class ApproveRegistrationView(APIView):
    """
    Approve pending registrations and create department memberships.

    Department Administrators can approve registrations only
    for departments they manage.

    Superusers can approve registrations across departments.

    Registrations cannot be approved for inactive departments.
    """

    permission_classes = [IsApprovedUser]

    def post(self, request, user_id):

        if not request.user.is_superuser:

            is_department_admin = _active_admin_memberships(request.user).exists()

            if not is_department_admin:
                return Response(
                    data={"message": "Administrator access required."},
                    status=status.HTTP_403_FORBIDDEN
                )

        with transaction.atomic():

            user, department = _lock_registration_user(user_id)

            if not request.user.is_superuser:

                if not can_manage_department(
                    request.user,
                    user.requested_department_id
                ):
                    return Response(
                        data={
                            "message": (
                                "You cannot approve registrations "
                                "for this department."
                            )
                        },
                        status=status.HTTP_403_FORBIDDEN
                    )

            if user.approval_status != "pending":
                return Response(
                    data={
                        "message": (
                            "Only pending registrations can be approved."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            if (
                user.requested_department_id is None
                or user.requested_role_id is None
            ):
                return Response(
                    data={
                        "message": (
                            "Registration must have a requested "
                            "department and role before approval."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if not department.is_active:
                return Response(
                    data={
                        "message": (
                            "Cannot approve registration "
                            "for an inactive department."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            if user.requested_role.name not in ("Nurse", "Doctor"):
                return Response(
                    data={
                        "message": (
                            "Only Nurse or Doctor registrations "
                            "can be approved."
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN
                )

            if DepartmentMembership.objects.filter(user=user).exists():
                return Response(
                    data={
                        "message": (
                            "This user already has a department membership."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            DepartmentMembership.objects.create(
                user=user,
                department=department,
                role_id=user.requested_role_id
            )

            user.approval_status = "approved"
            user.is_active = True

            user.save(
                update_fields=["approval_status", "is_active"]
            )

        return Response(
            data={"message": "Registration approved successfully."},
            status=status.HTTP_200_OK
        )

@method_decorator(csrf_protect, name="dispatch")
class RejectRegistrationView(APIView):
    """
    Reject pending registration requests.

    Superusers can reject registrations across departments.

    Department Administrators can reject registrations only
    for active departments they manage.
    """

    permission_classes = [IsApprovedUser]

    def post(self, request, user_id):

        if not request.user.is_superuser:

            is_administrator = _active_admin_memberships(request.user).exists()

            if not is_administrator:
                return Response(
                    data={"message": "Administrator access required."},
                    status=status.HTTP_403_FORBIDDEN
                )

        with transaction.atomic():

            user, department = _lock_registration_user(user_id)

            if not request.user.is_superuser:

                if not can_manage_department(
                    request.user,
                    user.requested_department_id
                ):
                    return Response(
                        data={
                            "message": (
                                "You cannot reject registrations "
                                "for this department."
                            )
                        },
                        status=status.HTTP_403_FORBIDDEN
                    )

            if user.approval_status != "pending":
                return Response(
                    data={
                        "message": (
                            "Only pending registrations can be rejected."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            rejected_user_id = user.pk
            try:
                user.delete()
            except (ProtectedError, RestrictedError):
                return Response(
                    data={
                        "message": (
                            "This registration cannot be rejected "
                            "while other records reference it."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

        return Response(
            data={
                "message": "Registration rejected successfully.",
                "id": rejected_user_id
            },
            status=status.HTTP_200_OK
        )

class StaffProfileView(APIView):
    """
    Retrieve an approved staff member's profile
    according to the requesting user's privileges.
    """

    permission_classes = [IsApprovedUser]

    def get(self, request, user_id):
        if can_view_inactive_staff(request.user):
            user = get_object_or_404(
                _staff_details_queryset(),
                id=user_id,
                approval_status="approved",
            )

            serializer_class = StaffDetailsSerializer
        else:
            user = get_object_or_404(
                User,
                id=user_id,
                is_active=True,
                approval_status="approved",
            )

            serializer_class = UserProfileSerializer

        serializer = serializer_class(user, context={"request": request})
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

class StaffListView(APIView):
    """
    List approved staff members based on the
    requesting user's administrative privileges.

    Regular staff can view active, approved accounts.
    Superusers and eligible Department Administrators
    can also view approved inactive accounts.
    """

    permission_classes = [IsApprovedUser]

    def get(self, request):
        can_view_inactive = can_view_inactive_staff(request.user)
        users = (
            _staff_details_queryset().filter(approval_status="approved").order_by("id")
        )

        if not can_view_inactive:
            serializer = StaffListSerializer(users.filter(is_active=True), many=True)
        else:
            managed_department_ids = set(
                _active_admin_memberships(request.user).values_list(
                    "department_id", flat=True
                )
            )

            serializer = AdminStaffListSerializer(
                users,
                many=True,
                context={
                    "request": request,
                    "admin_directory_access": True,
                    "managed_department_ids": managed_department_ids,
                },
            )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

@method_decorator(csrf_protect, name="dispatch")
class AdminStaffDetailView(APIView):
    permission_classes = [IsApprovedUser]

    def patch(self, request, user_id):
        actor_id = request.user.pk
        if actor_id == user_id or not can_view_inactive_staff(request.user):
            raise PermissionDenied("You cannot edit this staff account.")

        with transaction.atomic():
            managed_department_ids = set()
            if not request.user.is_superuser:
                managed_department_ids = set(
                    _locked_active_admin_memberships(request.user).values_list(
                        "department_id", flat=True
                    )
                )

            locked_users = _lock_staff_mutation_users(actor_id, user_id)
            actor = locked_users.get(actor_id)
            if not is_active_approved_user(actor) or (
                not actor.is_superuser and not managed_department_ids
            ):
                raise PermissionDenied("You cannot edit this staff account.")

            user = locked_users.get(user_id)
            if user is None or user.approval_status != "approved":
                raise NotFound()
            if not actor.is_superuser:
                prefetch_related_objects(
                    [user],
                    Prefetch(
                        "departmentmembership_set",
                        queryset=DepartmentMembership.objects.select_related("role"),
                    ),
                )
            if not can_edit_staff(actor, user, managed_department_ids):
                raise PermissionDenied("You cannot edit this staff account.")

            serializer = AdminStaffEditSerializer(user, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            _save_user(serializer)

        return Response({"id": user.pk, **serializer.data})


    def delete(self, request, user_id):
        _require_staff_deletion_access(request.user, user_id)
        try:
            with transaction.atomic():
                users = _lock_staff_mutation_users(request.user.pk, user_id)
                _require_staff_deletion_access(users.get(request.user.pk), user_id)
                user = users.get(user_id)
                if user is None or user.approval_status != "approved":
                    raise NotFound()
                blocker = _staff_deletion_role_blocker(user)
                if blocker:
                    return Response(blocker, status=status.HTTP_409_CONFLICT)

                target_id = user.pk
                user.delete()
                disconnect_user_websockets(target_id)
        except (ProtectedError, RestrictedError) as exc:
            return Response(_staff_protected_reference(exc), status=status.HTTP_409_CONFLICT)
        except IntegrityError as exc:
            if getattr(exc.__cause__, "sqlstate", None) != "23503":
                raise
            return Response(
                _deletion_blocker(
                    "concurrent_reference",
                    "A related record prevented deletion. Check eligibility again.",
                ),
                status=status.HTTP_409_CONFLICT,
            )

        return Response(status=status.HTTP_204_NO_CONTENT)


def _lock_staff_mutation_users(actor_id, target_id):
    # Keep primary-key order across both operations. The actor's lock must
    # allow foreign-key checks while another transaction holds the target.
    users = {}
    for user_id in sorted((actor_id, target_id)):
        user = User.objects.select_for_update(no_key=user_id == actor_id).filter(pk=user_id).first()
        if user is not None:
            users[user_id] = user
    return users


def _require_staff_deletion_access(actor, user_id):
    if not can_delete_staff_accounts(actor) or actor.pk == user_id:
        raise PermissionDenied("You cannot delete this staff account.")


def _deletion_blocker(code, message):
    return {"eligible": False, "code": code, "message": message}


def _staff_deletion_role_blocker(user):
    if user.is_superuser:
        return _deletion_blocker("superuser", "Superuser accounts cannot be deleted.")
    if user.departmentmembership_set.filter(role__name="Administrator").exists():
        return _deletion_blocker(
            "department_administrator",
            "Transfer this user's department administration before deleting the account.",
        )
    return None


def _staff_protected_reference(error):
    references = (
        error.protected_objects if isinstance(error, ProtectedError)
        else error.restricted_objects
    )
    models = {obj._meta.label_lower for obj in references}
    for model, code, label in (
        ("workflow.case", "protected_case", "case"),
        ("workflow.task", "protected_task", "task"),
        ("workflow.blocker", "protected_blocker", "blocker"),
    ):
        if model in models:
            return _deletion_blocker(
                code, f"This account is referenced by a protected {label} record."
            )
    return _deletion_blocker(
        "protected_reference", "A protected record still references this account."
    )


class AdminStaffDeletionEligibilityView(APIView):
    permission_classes = [IsApprovedUser]

    def get(self, request, user_id):
        _require_staff_deletion_access(request.user, user_id)
        user = get_object_or_404(User, pk=user_id, approval_status="approved")
        blocker = _staff_deletion_role_blocker(user)
        if blocker:
            return Response(blocker)
        try:
            Collector(using=user._state.db).collect([user])
        except (ProtectedError, RestrictedError) as exc:
            return Response(_staff_protected_reference(exc))
        return Response({"eligible": True, "code": None, "message": None})


@method_decorator(csrf_protect, name="dispatch")
class DeactivateStaffView(APIView):
    """
    Deactivate an approved staff account.

    Superusers can deactivate staff across all departments.

    Department Administrators can deactivate staff belonging
    to at least one active department they administer.

    Prevents self-deactivation and deactivation of users
    who currently hold a Department Administrator role.
    """

    permission_classes = [IsApprovedUser]

    def post(self, request, user_id):

        if request.user.id == user_id:
            return Response(
                data={"message": "You cannot deactivate your own account."},
                status=status.HTTP_403_FORBIDDEN
            )

        with transaction.atomic():

            if not request.user.is_superuser:

                managed_departments = _locked_active_admin_memberships(
                    request.user
                ).values_list("department_id", flat=True)

                can_deactivate = DepartmentMembership.objects.filter(
                    user_id=user_id,
                    department_id__in=managed_departments
                ).exists()

                if not can_deactivate:
                    return Response(
                        data={
                            "message": (
                                "You can only deactivate staff belonging "
                                "to a department you administer."
                            )
                        },
                        status=status.HTTP_403_FORBIDDEN
                    )

            user = get_object_or_404(
                User.objects.select_for_update(),
                id=user_id,
                approval_status="approved"
            )

            if not user.is_active:
                return Response(
                    data={"message": "This account is already deactivated."},
                    status=status.HTTP_409_CONFLICT
                )

            is_department_administrator = (
                DepartmentMembership.objects.filter(
                    user=user,
                    role__name="Administrator"
                ).exists()
            )

            if is_department_administrator:
                return Response(
                    data={
                        "message": (
                            "Cannot deactivate a Department Administrator. "
                            "Transfer administration first."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            user.is_active = False

            user.save(
                update_fields=["is_active"]
            )

        return Response(
            data={"message": "Staff account deactivated successfully."},
            status=status.HTTP_200_OK
        )

@method_decorator(csrf_protect, name="dispatch")
class ActivateStaffView(APIView):
    """
    Reactivate an approved staff account.

    Superusers can reactivate staff across all departments.

    Any approved, active Department Administrator belonging
    to at least one active department can reactivate staff,
    regardless of the target staff member's department.

    Prevents activating accounts that are already active.
    """

    permission_classes = [IsApprovedUser]

    def post(self, request, user_id):

        with transaction.atomic():

            if not request.user.is_superuser:

                is_administrator = _locked_active_admin_memberships(request.user).exists()

                if not is_administrator:
                    return Response(
                        data={"message": "Administrator access required."},
                        status=status.HTTP_403_FORBIDDEN
                    )

            user = get_object_or_404(
                User.objects.select_for_update(),
                id=user_id,
                approval_status="approved"
            )

            if user.is_active:
                return Response(
                    data={"message": "This account is already activated."},
                    status=status.HTTP_409_CONFLICT
                )

            user.is_active = True

            user.save(
                update_fields=["is_active"]
            )

        return Response(
            data={"message": "Staff account activated successfully."},
            status=status.HTTP_200_OK
        )

@require_GET
def generate_token(request):
    csrf_token = get_token(request)

    return JsonResponse({"csrf_token": csrf_token})
