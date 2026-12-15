from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

class Department(models.Model):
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
        db_table = "accounts_department"

        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="unique_department_name_ci",
            ),
        ]

    def __str__(self):
        return self.name


class Role(models.Model):
    name = models.CharField(
        max_length=100,
        unique=True
    )

    description = models.TextField(
        blank=True
    )

    class Meta:
        db_table = "accounts_role"

    def __str__(self):
        return self.name


class DepartmentMembership(models.Model):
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
        db_table = "accounts_departmentmembership"

        constraints = [
            models.UniqueConstraint(
                fields=["user", "department"],
                name="unique_user_department"
            )
        ]

    def __str__(self):
        return f"{self.user.name} - {self.department.name} - {self.role.name}"
