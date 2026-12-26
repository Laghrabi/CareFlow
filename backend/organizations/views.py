from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework.exceptions import ValidationError
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.models import User
from .models import (
    Department,
    DepartmentMembership,
    Role,
)
from accounts.permissions import (
    IsApprovedUser,
    _active_admin_memberships,
    can_manage_department,
    is_active_approved_user,
    can_view_inactive_staff,
)
from .serializers import (
    PublicDepartmentSerializer,
    DepartmentSerializer,
    DepartmentCreateSerializer,
    DepartmentMembershipSerializer,
    RoleSerializer,
    TransferDepartmentAdministratorSerializer,
)
from django.db.models import Q, Prefetch
from workflow.models import Task
from collaboration.services.events import handle_event

def _save_department(serializer):
    """Save a department and translate uniqueness conflicts into name errors.

    Use an atomic block to roll back the failed save before handling the
    constraint violation. Propagate unrelated integrity errors.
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
            and constraint_name in (
                "unique_department_name_ci",
                "accounts_department_name_key",
            )
        ):
            raise ValidationError({
                "name": [
                    "A department with this name already exists."
                ]
            }) from exc

        raise

def _department_queryset():
    """Return departments with Administrator memberships prefetched."""
    administrator_memberships = (
        DepartmentMembership.objects.filter(
            role__name="Administrator"
        ).select_related("user").order_by("id")
    )

    return Department.objects.prefetch_related(
        Prefetch(
            "departmentmembership_set",
            queryset=administrator_memberships,
            to_attr="administrator_memberships",
        )
    )

@method_decorator(csrf_protect, name="dispatch")
class DepartmentListCreateView(APIView):
    """
    List and create departments.

    Anyone can list departments.

    Superusers and approved department administrators
    can create departments and appoint their Administrator.
    """

    permission_classes = [IsApprovedUser]

    def get_permissions(self):
        """Allow public GET requests and use the approval gate for other methods."""

        if self.request.method == "GET":
            return [AllowAny()]

        return super().get_permissions()

    def get(self, request):
        """Return public department data or administrative details for approved users."""

        if is_active_approved_user(request.user):
            departments = _department_queryset().order_by("id")
            serializer_class = DepartmentSerializer
        else:
            departments = Department.objects.all().order_by("id")
            serializer_class = PublicDepartmentSerializer

        serializer = serializer_class(departments, many=True)
        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        """Create a department and appoint its Administrator in one transaction.

        Require a Superuser or an Administrator of an active department, then
        record the department creation notification for the appointee.
        """

        if not request.user.is_superuser:

            is_administrator = _active_admin_memberships(request.user).exists()

            if not is_administrator:
                return Response(
                    data={"message": "Administrator access required."},
                    status=status.HTTP_403_FORBIDDEN
                )

        serializer = DepartmentCreateSerializer(data=request.data)

        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            department = _save_department(serializer)
            handle_event(
                event_type="department.created",
                recipient=serializer.validated_data["administrator"],
                department_name=department.name,
            )

        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED
        )

@method_decorator(csrf_protect, name="dispatch")
class DepartmentDetailView(APIView):
    """Retrieve a department for approved users."""

    permission_classes = [IsApprovedUser]

    def get(self, request, department_id):
        """Return department details with the current Administrator."""
        department = get_object_or_404(
            _department_queryset(),
            id=department_id,
        )

        serializer = DepartmentSerializer(department)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK,
        )

@method_decorator(csrf_protect, name="dispatch")
class DepartmentMembershipListCreateView(APIView):
    """List department memberships and add clinical staff to active departments.

    Active, approved users may list memberships subject to visibility rules.
    Superusers and administrators of the target department may add staff.
    """

    permission_classes = [IsApprovedUser]

    def get(self, request):
        """Return visible memberships, optionally filtered by a positive department ID."""

        memberships = DepartmentMembership.objects.select_related(
            "user",
            "user__requested_role",
            "role",
        ).order_by("id")

        if not request.user.is_superuser:
            memberships = memberships.filter(
                user__approval_status="approved"
            )

            if not can_view_inactive_staff(request.user):
                memberships = memberships.filter(
                    user__is_active=True
                )

        department_id = request.query_params.get("department_id")

        if department_id is not None:

            if not department_id.isdecimal() or int(department_id) < 1:
                return Response(
                    data={
                        "department_id": [
                            "A positive integer is required."
                        ]
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            memberships = memberships.filter(
                department_id=int(department_id)
            )

        serializer = DepartmentMembershipSerializer(memberships, many=True)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )

    def post(self, request):
        """Add active, approved clinical staff to an active department.

        Lock the department before checking management access, then lock the
        candidate before checking eligibility and duplicate membership. Assign
        the registered clinical role and record the notification atomically.
        """

        if not request.user.is_superuser:

            is_administrator = _active_admin_memberships(request.user).exists()

            if not is_administrator:
                return Response(
                    data={"message": "Administrator access required."},
                    status=status.HTTP_403_FORBIDDEN
                )

        serializer = DepartmentMembershipSerializer(data=request.data)

        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]
        department = serializer.validated_data["department"]

        with transaction.atomic():

            department = get_object_or_404(
                Department.objects.select_for_update(),
                id=department.id
            )

            if not department.is_active:
                return Response(
                    data={
                        "message": (
                            "Cannot modify memberships "
                            "of an inactive department."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            if not request.user.is_superuser:

                if not can_manage_department(
                    request.user,
                    department.id
                ):
                    return Response(
                        data={
                            "message": (
                                "You cannot add staff "
                                "to this department."
                            )
                        },
                        status=status.HTTP_403_FORBIDDEN
                    )

            user = get_object_or_404(
                User.objects.select_for_update(),
                id=user.id
            )

            if not user.is_active or user.approval_status != "approved":
                return Response(
                    data={
                        "user": [
                            "Only active, approved staff can be "
                            "assigned to departments."
                        ]
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if (
                user.requested_role_id is None
                or user.requested_role.name not in ("Nurse", "Doctor")
            ):
                return Response(
                    data={
                        "user": [
                            "Only staff registered as a Nurse or Doctor "
                            "can be added to a department."
                        ]
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if DepartmentMembership.objects.filter(
                user=user,
                department=department
            ).exists():
                return Response(
                    data={
                        "message": (
                            "This user already belongs "
                            "to this department."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            serializer.save(
                user=user,
                department=department,
                role=user.requested_role
            )
            handle_event(
                event_type="department.member_added",
                recipient=user,
                department_name=department.name,
                role_name=user.requested_role.name,
            )

        return Response(
            serializer.data,
            status=status.HTTP_201_CREATED
        )

@method_decorator(csrf_protect, name="dispatch")
class DepartmentMembershipDetailView(APIView):
    """Remove memberships from active departments within the actor's management scope.

    Superusers may act across departments. Protect the last Administrator
    and memberships needed for unfinished task responsibilities.
    """

    permission_classes = [IsApprovedUser]

    def delete(self, request, membership_id):
        """Remove the membership and record a notification in one transaction.

        Lock the department and re-fetch the locked membership before checking
        scope and department safeguards. Reject removal if it would leave the
        department without an Administrator or disrupt unfinished work.
        """

        if not request.user.is_superuser:

            is_administrator = _active_admin_memberships(request.user).exists()

            if not is_administrator:
                return Response(
                    data={"message": "Administrator access required."},
                    status=status.HTTP_403_FORBIDDEN
                )

        with transaction.atomic():

            membership = get_object_or_404(
                DepartmentMembership,
                id=membership_id
            )

            department = get_object_or_404(
                Department.objects.select_for_update(),
                id=membership.department_id
            )

            if not department.is_active:
                return Response(
                    data={
                        "message": (
                            "Cannot modify memberships "
                            "of an inactive department."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            membership = get_object_or_404(
                DepartmentMembership.objects.select_for_update(),
                id=membership_id,
                department=department
            )

            if not request.user.is_superuser:

                if not can_manage_department(
                    request.user,
                    membership.department_id
                ):
                    return Response(
                        data={
                            "message": (
                                "You cannot remove staff "
                                "from this department."
                            )
                        },
                        status=status.HTTP_403_FORBIDDEN
                    )

            if membership.role.name == "Administrator":

                another_administrator_exists = (
                    DepartmentMembership.objects.filter(
                        department=department,
                        role__name="Administrator"
                    ).exclude(
                        id=membership.id
                    ).exists()
                )

                if not another_administrator_exists:
                    return Response(
                        data={
                            "message": (
                                "Cannot delete the department's "
                                "only Administrator."
                            )
                        },
                        status=status.HTTP_409_CONFLICT
                    )

            if _membership_has_unfinished_tasks(membership):
                return Response(
                    data={
                        "message": (
                            "Cannot remove this department membership "
                            "while the staff member has unfinished task "
                            "responsibilities in this department."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            recipient = membership.user
            membership.delete()
            handle_event(
                event_type="department.member_removed",
                recipient=recipient,
                department_name=department.name,
            )

        return Response(status=status.HTTP_204_NO_CONTENT)

@method_decorator(csrf_protect, name="dispatch")
class RoleListView(APIView):
    """Expose the predefined clinical roles available for public registration."""
    permission_classes = [AllowAny]

    def get(self, request):
        """Return the Nurse and Doctor roles in ID order."""
        roles = Role.objects.filter(
            name__in=["Nurse", "Doctor"]
        ).order_by("id")

        serializer = RoleSerializer(roles, many=True)

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )

@method_decorator(csrf_protect, name="dispatch")
class TransferDepartmentAdministratorView(APIView):
    """Transfer administration of an active department to an eligible account.

    Only a Superuser or the department's current Administrator may act.
    Restore the previous Administrator's clinical role when available.
    Remove a nonclinical Superuser's membership only if unfinished work permits.
    """

    permission_classes = [IsApprovedUser]

    def post(self, request, department_id):
        """Transfer administration and record both notifications atomically.

        Lock the department, successor, and relevant memberships before changing
        roles. Recheck successor eligibility and require exactly one current
        Administrator. Preserve unfinished task responsibilities and update the
        department timestamp after the transfer.
        """

        with transaction.atomic():

            department = get_object_or_404(
                Department.objects.select_for_update(),
                id=department_id
            )

            if not department.is_active:
                return Response(
                    data={
                        "message": (
                            "Cannot transfer administration "
                            "of an inactive department."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            if not request.user.is_superuser:

                if not can_manage_department(
                    request.user,
                    department.id
                ):
                    return Response(
                        data={
                            "message": (
                                "You cannot transfer administration "
                                "of this department."
                            )
                        },
                        status=status.HTTP_403_FORBIDDEN
                    )

            serializer = TransferDepartmentAdministratorSerializer(
                data=request.data
            )

            serializer.is_valid(raise_exception=True)

            new_administrator = serializer.validated_data[
                "new_administrator"
            ]

            new_administrator = get_object_or_404(
                User.objects.select_for_update(),
                id=new_administrator.id
            )

            if (
                not new_administrator.is_active
                or new_administrator.approval_status != "approved"
            ):
                return Response(
                    data={
                        "message": (
                            "The new Administrator must be "
                            "an active, approved user."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if (
                not new_administrator.is_superuser
                and (
                    new_administrator.requested_role_id is None
                    or new_administrator.requested_role.name
                    not in ("Nurse", "Doctor")
                )
            ):
                return Response(
                    data={
                        "message": (
                            "A staff Administrator must have "
                            "a registered Nurse or Doctor profession."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            administrator_role = Role.objects.get(
                name="Administrator"
            )

            current_administrators = (
                DepartmentMembership.objects.select_for_update().filter(
                    department=department,
                    role=administrator_role
                )
            )

            if current_administrators.count() != 1:
                return Response(
                    data={
                        "message": (
                            "This department must have exactly one "
                            "current Administrator before transferring."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            current_membership = current_administrators.first()

            if current_membership.user_id == new_administrator.id:
                return Response(
                    data={
                        "message": (
                            "The selected user is already "
                            "this department's Administrator."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            new_membership = (
                DepartmentMembership.objects.select_for_update().filter(
                    user=new_administrator,
                    department=department
                ).first()
            )

            previous_administrator_id = current_membership.user_id

            previous_administrator = current_membership.user

            previous_profession = previous_administrator.requested_role

            previous_administrator_remained_member = (
                previous_profession is not None
                and previous_profession.name in ("Nurse", "Doctor")
            )

            if previous_administrator_remained_member:

                current_membership.role = previous_profession

                current_membership.save(
                    update_fields=["role"]
                )

            elif previous_administrator.is_superuser:

                if _membership_has_unfinished_tasks(current_membership):
                    return Response(
                        data={
                            "message": (
                                "Cannot remove the previous Administrator's "
                                "membership while they have unfinished "
                                "task responsibilities in this department."
                            )
                        },
                        status=status.HTTP_409_CONFLICT
                    )

                current_membership.delete()

            else:

                return Response(
                    data={
                        "message": (
                            "Cannot restore the previous Administrator's "
                            "clinical role. Assign their Nurse or Doctor "
                            "profession before transferring."
                        )
                    },
                    status=status.HTTP_409_CONFLICT
                )

            if new_membership is None:

                DepartmentMembership.objects.create(
                    user=new_administrator,
                    department=department,
                    role=administrator_role
                )

            else:

                new_membership.role = administrator_role

                new_membership.save(
                    update_fields=["role"]
                )

            department.save(update_fields=["updated_at"])
            handle_event(
                event_type="department.admin_assigned",
                recipient=new_administrator,
                department_name=department.name,
            )
            handle_event(
                event_type="department.admin_removed",
                recipient=previous_administrator,
                department_name=department.name,
            )

        return Response(
            data={
                "message": (
                    "Department administration transferred successfully."
                ),
                "department_id": department.id,
                "previous_administrator_id": previous_administrator_id,
                "new_administrator_id": new_administrator.id
            },
            status=status.HTTP_200_OK
        )

def _membership_has_unfinished_tasks(membership):
    """
    Check whether removing a department membership
    would affect unfinished task ownership.
    """

    return Task.objects.filter(
        Q(
            current_assignee_id=membership.user_id,
            assigned_department_id=membership.department_id,
        )
        | Q(
            original_assigner_id=membership.user_id,
            case__lead_department_id=membership.department_id,
        ),
        status__in=Task.ACTIVE_STATUSES,
    ).exists()