from rest_framework import serializers
from rest_framework.validators import UniqueValidator
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from .models import User
from organizations.models import (
    Department,
    Role,
    DepartmentMembership,
)
from .permissions import can_be_department_admin, can_delete_staff_accounts, can_edit_staff


def _has_active_admin_role(user):
    """
    Check whether the staff member holds an Administrator
    role in at least one active department.
    """

    memberships = list(user.departmentmembership_set.all())
    index = 0

    while index < len(memberships):
        membership = memberships[index]

        if (
            membership.role.name == "Administrator"
            and membership.department.is_active
        ):
            return True

        index += 1

    return False

class NormalizedEmailField(serializers.EmailField):
    """
    Validate and normalize email addresses during serialization.

    Reuse DRF's email validation, remove surrounding whitespace,
    and normalize the email domain using Django's UserManager.
    """
    
    def to_internal_value(self, data):
        """
        Convert an incoming email value into a validated,
        normalized email string.
        """
        
        email = super().to_internal_value(data)
        return User.objects.normalize_email(email.strip())

class RegisterSerializer(serializers.ModelSerializer):
    email = NormalizedEmailField(
        max_length=255,
        validators=[UniqueValidator(queryset=User.objects.all())],
    )
    requested_department = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.filter(is_active=True),
        required=True,
        allow_null=False,
    )

    requested_role = serializers.PrimaryKeyRelatedField(
        queryset=Role.objects.all(),
        required=True,
        allow_null=False,
    )

    class Meta:
        model = User
        fields = [
            "name",
            "email",
            "password",
            "requested_department",
            "requested_role",
        ]

        extra_kwargs = {
            "password": {
                "write_only": True,
                "required": True,
            }
        }

    def create(self, validated_data):
        """
        Create an inactive user awaiting administrator approval.
        """

        return User.objects.create_user(
            **validated_data,
            is_active=False,
            approval_status="pending",
            is_staff=False,
            is_superuser=False,
        )

    def validate_password(self, value):
        """
        Validate the password using Django's password validators.
        """

        user = User(
            name=self.initial_data.get("name", ""),
            email=self.initial_data.get("email", ""),
        )

        try:
            validate_password(value, user=user)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages)

        return value

    def validate_requested_role(self, value):
        if value.name not in ("Nurse", "Doctor"):
            raise serializers.ValidationError(
                "This role is not available for public registration."
            )

        return value


class PendingRegistrationSerializer(serializers.ModelSerializer):
    requested_department_name = serializers.CharField(
        source="requested_department.name",
        read_only=True,
        allow_null=True
    )

    requested_role_name = serializers.CharField(
        source="requested_role.name",
        read_only=True,
        allow_null=True
    )

    class Meta:
        model = User
        fields = [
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
        ]
        read_only_fields = fields

class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "name",
            "email",
            "avatar",
            "date_joined",
        ]
        read_only_fields = fields

class DepartmentMembershipSummarySerializer(
    serializers.ModelSerializer
):
    department_id = serializers.IntegerField(read_only=True)

    department_name = serializers.CharField(
        source="department.name",
        read_only=True,
    )

    department_is_active = serializers.BooleanField(
        source="department.is_active",
        read_only=True,
    )

    role_id = serializers.IntegerField(read_only=True)

    role_name = serializers.CharField(
        source="role.name",
        read_only=True,
    )

    class Meta:
        model = DepartmentMembership
        fields = [
            "department_id",
            "department_name",
            "department_is_active",
            "role_id",
            "role_name",
        ]
        read_only_fields = fields

class StaffDetailsSerializer(UserProfileSerializer):
    profession = serializers.CharField(
        source="requested_role.name",
        read_only=True,
        allow_null=True,
    )

    is_department_admin = serializers.SerializerMethodField()

    department_memberships = DepartmentMembershipSummarySerializer(
        source="departmentmembership_set",
        many=True,
        read_only=True,
    )

    class Meta(UserProfileSerializer.Meta):
        fields = UserProfileSerializer.Meta.fields + [
            "is_active",
            "profession",
            "is_department_admin",
            "department_memberships",
        ]
        read_only_fields = fields

    def get_is_department_admin(self, obj):
        return _has_active_admin_role(obj)

class CurrentUserSerializer(StaffDetailsSerializer):
    class Meta(StaffDetailsSerializer.Meta):
        fields = StaffDetailsSerializer.Meta.fields + [
            "is_superuser",
        ]
        read_only_fields = fields

class UpdateProfileSerializer(serializers.ModelSerializer):
    email = NormalizedEmailField(
        max_length=255,
        validators=[UniqueValidator(queryset=User.objects.all())],
    )
    class Meta:
        model = User
        fields = [
            "name",
            "email",
            "avatar",
        ]

class AdminStaffEditSerializer(serializers.ModelSerializer):
    email = NormalizedEmailField(
        max_length=255,
        validators=[UniqueValidator(queryset=User.objects.all())],
    )

    class Meta:
        model = User
        fields = ["name", "email"]

    def validate(self, attrs):
        if self.initial_data.keys() - self.fields.keys():
            raise serializers.ValidationError("Only name and email can be edited.")
        if not attrs:
            raise serializers.ValidationError("Supply a name or email to update.")
        return attrs

    def update(self, instance, validated_data):
        instance.name = validated_data.get("name", instance.name)
        instance.email = validated_data.get("email", instance.email)
        instance.save(update_fields=validated_data.keys())
        return instance


class StaffListSerializer(serializers.ModelSerializer):
    """
    Serialize basic information of staff members for the staff directory.
    """

    profession = serializers.CharField(
        source="requested_role.name",
        read_only=True,
        allow_null=True,
    )

    is_department_admin = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "name",
            "email",
            "avatar",
            "is_active",
            "profession",
            "is_department_admin",
        ]
        read_only_fields = fields

    def get_is_department_admin(self, obj):
        return _has_active_admin_role(obj)

class AdminStaffListSerializer(StaffListSerializer):
    """
    Extend the common staff directory information with
    administrative action permissions.
    """

    can_edit = serializers.SerializerMethodField()
    can_request_delete = serializers.SerializerMethodField()
    can_activate = serializers.SerializerMethodField()
    can_deactivate = serializers.SerializerMethodField()
    can_be_department_admin = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = StaffListSerializer.Meta.fields + [
            "can_edit",
            "can_request_delete",
            "can_activate",
            "can_deactivate",
            "can_be_department_admin",
        ]
        read_only_fields = fields

    def get_can_be_department_admin(self, obj):
        return can_be_department_admin(obj)

    def get_can_request_delete(self, obj):
        request = self.context.get("request")
        return (
            request is not None
            and can_delete_staff_accounts(request.user)
            and obj.approval_status == "approved"
            and not obj.is_superuser
        )

    def get_can_edit(self, obj):
        request = self.context.get("request")
        return request is not None and can_edit_staff(
            request.user, obj, self.context.get("managed_department_ids", set())
        )

    def get_can_activate(self, obj):
        return (
            self.context.get("admin_directory_access", False)
            and obj.approval_status == "approved"
            and not obj.is_active
        )

    def get_can_deactivate(self, obj):
        request = self.context.get("request")

        if (
            request is None
            or not self.context.get("admin_directory_access", False)
            or not obj.is_active
            or obj.approval_status != "approved"
            or request.user.pk == obj.pk
        ):
            return False

        managed_departments = self.context.get("managed_department_ids", set())

        allowed = request.user.is_superuser
        memberships = list(obj.departmentmembership_set.all())
        index = 0

        while index < len(memberships):
            membership = memberships[index]

            if membership.role.name == "Administrator":
                return False

            if membership.department_id in managed_departments:
                allowed = True

            index += 1

        return allowed
