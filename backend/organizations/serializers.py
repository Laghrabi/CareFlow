from django.db import transaction
from django.db.models import Value
from django.db.models.functions import Lower
from rest_framework import serializers
from accounts.models import User
from .models import (
    Department,
    DepartmentMembership,
    Role,
)

_INELIGIBLE_ADMINISTRATOR = "The administrator must be an active, approved user."


def _administrator_validation_error(user):
    """Return an eligibility error or None for a department Administrator candidate.

    Require an active, approved account and a registered clinical profession
    unless the candidate is a Superuser.
    """
    if not user.is_active or user.approval_status != "approved":
        return _INELIGIBLE_ADMINISTRATOR

    if not user.is_superuser and (
        user.requested_role_id is None
        or user.requested_role.name not in ("Nurse", "Doctor")
    ):
        return "A staff Administrator must be a registered Nurse or Doctor."

    return None


def _validate_department_name(value):
    """
    Validate department name uniqueness regardless of capitalization.
    """

    value = value.strip()

    if not value:
        raise serializers.ValidationError(
            "Department name cannot be empty."
        )

    departments = Department.objects.alias(
        normalized_name=Lower("name")
    ).filter(
        normalized_name=Lower(Value(value))
    )

    if departments.exists():
        raise serializers.ValidationError(
            "A department with this name already exists."
        )

    return value

class PublicDepartmentSerializer(serializers.ModelSerializer):
    """Expose basic department information for public consumers such as registration."""
    class Meta:
        """Declare public fields and keep lifecycle flags read-only."""
        model = Department

        fields = [
            "id",
            "name",
            "description",
            "is_active",
            "accepts_new_tasks",
        ]

        read_only_fields = [
            "id",
            "is_active",
            "accepts_new_tasks",
        ]


class DepartmentSerializer(PublicDepartmentSerializer):
    """Add timestamps and current Administrator details to department responses."""
    administrator = serializers.SerializerMethodField()

    class Meta(PublicDepartmentSerializer.Meta):
        """Declare the read-only department detail payload."""
        fields = PublicDepartmentSerializer.Meta.fields + [
            "created_at",
            "updated_at",
            "administrator",
        ]

        read_only_fields = (
            PublicDepartmentSerializer.Meta.read_only_fields + [
                "name",
                "description",
                "created_at",
                "updated_at",
                "administrator",
            ]
        )

    def get_administrator(self, obj):
        """Return the first Administrator's public details, or None if absent.

        Use prefetched memberships when provided and query the department otherwise.
        """
        memberships = getattr(
            obj,
            "administrator_memberships",
            None,
        )

        if memberships is None:
            membership = DepartmentMembership.objects.filter(
                department=obj,
                role__name="Administrator",
            ).select_related("user").order_by("id").first()
        elif not memberships:
            return None
        else:
            membership = memberships[0]

        if membership is None:
            return None

        return {
            "id": membership.user_id,
            "name": membership.user.name,
            "avatar": membership.user.avatar,
        }

class DepartmentCreateSerializer(serializers.ModelSerializer):
    """Validate a new department and appoint an eligible Administrator."""
    administrator = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        write_only=True,
        required=True,
    )

    class Meta:
        """Add the write-only Administrator selection to department creation."""
        model = Department
        fields = PublicDepartmentSerializer.Meta.fields + ["administrator"]
        read_only_fields = PublicDepartmentSerializer.Meta.read_only_fields.copy()

    def validate_name(self, value):
        """Return a trimmed department name after checking case-insensitive uniqueness."""
        return _validate_department_name(value)

    def validate_administrator(self, value):
        """Reject a candidate who cannot administer the department."""
        error = _administrator_validation_error(value)
        if error is not None:
            raise serializers.ValidationError(error)
        return value

    def create(self, validated_data):
        """Create the department and its Administrator membership atomically.

        Lock and revalidate the appointee before saving so a concurrent account
        change cannot leave the new department with an ineligible Administrator.
        """
        administrator = validated_data.pop("administrator")

        with transaction.atomic():
            administrator = (
                User.objects.select_for_update()
                .filter(id=administrator.id)
                .first()
            )

            error = (
                _INELIGIBLE_ADMINISTRATOR
                if administrator is None
                else _administrator_validation_error(administrator)
            )
            if error is not None:
                raise serializers.ValidationError({"administrator": [error]})

            administrator_role = Role.objects.get(
                name="Administrator"
            )

            department = Department.objects.create(
                **validated_data
            )

            DepartmentMembership.objects.create(
                user=administrator,
                department=department,
                role=administrator_role,
            )

        return department

class DepartmentMembershipSerializer(serializers.ModelSerializer):
    """
    Serialize department memberships with staff identity,
    registered profession, department role and account activity.

    Clinical roles are assigned automatically from the user's
    registered profession.
    """

    user_name = serializers.CharField(
        source="user.name",
        read_only=True,
    )

    user_avatar = serializers.CharField(
        source="user.avatar",
        read_only=True,
        allow_null=True,
    )

    profession = serializers.CharField(
        source="user.requested_role.name",
        read_only=True,
        allow_null=True,
    )

    role_name = serializers.CharField(
        source="role.name",
        read_only=True,
    )

    is_active = serializers.BooleanField(
        source="user.is_active",
        read_only=True,
    )

    class Meta:
        """Expose membership details and keep the assigned role read-only."""
        model = DepartmentMembership

        fields = [
            "id",
            "user",
            "department",
            "role",
            "user_name",
            "user_avatar",
            "profession",
            "role_name",
            "is_active",
        ]

        read_only_fields = [
            "id",
            "role",
            "user_name",
            "user_avatar",
            "profession",
            "role_name",
            "is_active",
        ]

    def validate(self, attrs):
        """Reject a client-supplied role because the server assigns it."""

        if "role" in self.initial_data:
            raise serializers.ValidationError({
                "role": [
                    "The membership role is assigned automatically."
                ]
            })

        return attrs

class RoleSerializer(serializers.ModelSerializer):
    """Serialize the identifier, name, and description of a role."""
    class Meta:
        """Define the fields returned by the public role list."""
        model = Role
        fields = [
            "id",
            "name",
            "description",
        ]
        read_only_fields = ["id"]


class TransferDepartmentAdministratorSerializer(serializers.Serializer):
    """Validate the user selected to receive department administration."""
    new_administrator = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=True,
    )
