from django.contrib.auth.models import AbstractUser
from django.db import models

from .managers import UserManager


class User(AbstractUser):
    """Represent an account identified by a unique email address.

    Keep approval and activity separate. Optional registration references
    record the requested department and profession before membership is granted.
    """
    APPROVAL_CHOICES = [
        ("approved", "Approved"),
        ("pending", "Pending"),
        ("rejected", "Rejected"),
    ]

    username = None

    name = models.CharField(max_length=100)

    email = models.EmailField(
        max_length=255,
        unique=True
    )

    avatar = models.CharField(
        max_length=500,
        null=True,
        blank=True
    )

    approval_status = models.CharField(
        max_length=10,
        choices=APPROVAL_CHOICES,
        default="pending"
    )

    requested_department = models.ForeignKey(
        "organizations.Department",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registration_requests"
    )

    requested_role = models.ForeignKey(
        "organizations.Role",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="registration_requests"
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    objects = UserManager()

    def __str__(self):
        """Return the account email address."""
        return self.email