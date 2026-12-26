from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

class Department(models.Model):
    """Represent a department with a case-insensitive unique name.

    Retain activity and task-acceptance flags for workflow eligibility and
    allow missing timestamps on historical records.
    """
    name = models.CharField(
        max_length=100,
        unique=True
    )

    description = models.TextField(
        blank=True
    )

    is_active = models.BooleanField(default=True)

    accepts_new_tasks = models.BooleanField(default=True)

    created_at = models.DateTimeField(
    auto_now_add=True,
    null=True,
    blank=True,
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        null=True,
        blank=True,
    )

    class Meta:
        """Map departments to the legacy table and enforce name uniqueness."""
        db_table = "accounts_department"

        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="unique_department_name_ci",
            ),
        ]

    def __str__(self):
        """Return the department name."""
        return self.name


class Role(models.Model):
    """Represent a named role used by registrations and memberships."""
    name = models.CharField(
        max_length=100,
        unique=True
    )

    description = models.TextField(
        blank=True
    )

    class Meta:
        """Map roles to the existing accounts table."""
        db_table = "accounts_role"

    def __str__(self):
        """Return the role name."""
        return self.name


class DepartmentMembership(models.Model):
    """Link a user to one role per department.

    Deleting the user removes the membership. Referenced departments and
    roles are protected while the membership exists.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE
    )

    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT
    )

    role = models.ForeignKey(
        Role,
        on_delete=models.PROTECT
    )

    class Meta:
        """Enforce one membership per user and department."""
        db_table = "accounts_departmentmembership"

        constraints = [
            models.UniqueConstraint(
                fields=["user", "department"],
                name="unique_user_department"
            )
        ]

    def __str__(self):
        """Return the user, department, and role for this membership."""
        return f"{self.user.name} - {self.department.name} - {self.role.name}"
