from django.db import transaction
from django.db.models import Value
from django.db.models.functions import Lower
from rest_framework import serializers
from accounts.models import User
from .models import (
    Department,
    DepartmentMembership,
    Role,
    RolePermission,
)
from accounts.permissions_catalog import ALLOWED_PERMISSIONS

_INELIGIBLE_ADMINISTRATOR = "The administrator must be an active, approved user."


def _administrator_validation_error(user):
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
    class Meta:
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
    administrator = serializers.SerializerMethodField()

    class Meta(PublicDepartmentSerializer.Meta):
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
    administrator = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        write_only=True,
        required=True,
    )

    class Meta:
        model = Department
        fields = PublicDepartmentSerializer.Meta.fields + ["administrator"]
        read_only_fields = PublicDepartmentSerializer.Meta.read_only_fields.copy()

    def validate_name(self, value):
        return _validate_department_name(value)

    def validate_administrator(self, value):
        error = _administrator_validation_error(value)
        if error is not None:
            raise serializers.ValidationError(error)
        return value

    def create(self, validated_data):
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

        if "role" in self.initial_data:
            raise serializers.ValidationError({
                "role": [
                    "The membership role is assigned automatically."
                ]
            })

        return attrs

class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = [
            "id",
            "name",
            "description",
        ]
        read_only_fields = ["id"]


class RolePermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = RolePermission
        fields = [
            "id",
            "role",
            "codename",
        ]
        read_only_fields = ["id"]

    def validate_codename(self, value):
        if value not in ALLOWED_PERMISSIONS:
            raise serializers.ValidationError(
                "Unsupported permission codename."
            )

        return value

class TransferDepartmentAdministratorSerializer(serializers.Serializer):
    new_administrator = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=True,
    )
