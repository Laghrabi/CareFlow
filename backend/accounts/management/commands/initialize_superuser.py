import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, connection, transaction


class Command(BaseCommand):
    """Bootstrap the initial Superuser for an empty CareFlow database."""
    help = "Create the initial CareFlow Superuser on an empty database."

    def handle(self, *args, **options):
        """Create the initial Superuser from validated environment credentials.

        Take a transaction-scoped PostgreSQL advisory lock so concurrent
        initializers cannot both observe an empty user table. Preserve an
        existing usable Superuser. Raise CommandError if users exist without
        one or if bootstrap credentials are missing or invalid.
        """
        User = get_user_model()

        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_advisory_xact_lock(%s, %s)",
                        [0x43415245, 0x53555052],
                    )

                superusers = User.objects.filter(
                    is_superuser=True, is_staff=True, is_active=True,
                    approval_status="approved",
                ).only("password")
                if any(user.password and user.has_usable_password() for user in superusers):
                    self.stdout.write("An active, approved Superuser already exists.")
                    return

                if User.objects.exists():
                    raise CommandError("The database contains users but no usable Superuser.")

                email = User.objects.normalize_email(
                    os.environ.get("DJANGO_SUPERUSER_EMAIL", "").strip()
                )
                name = os.environ.get("DJANGO_SUPERUSER_NAME", "").strip()
                password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
                if not email or not name or not password.strip():
                    raise CommandError(
                        "DJANGO_SUPERUSER_EMAIL, DJANGO_SUPERUSER_NAME, and "
                        "DJANGO_SUPERUSER_PASSWORD are required on an empty database."
                    )

                try:
                    User._meta.get_field("email").clean(email, None)
                    User._meta.get_field("name").clean(name, None)
                    validate_password(password, user=User(email=email, name=name))
                except ValidationError:
                    raise CommandError("Invalid initial Superuser credentials.") from None

                User.objects.create_superuser(email=email, name=name, password=password)
        except IntegrityError:
            raise CommandError("Initial Superuser could not be created due to a database conflict.") from None

        self.stdout.write(self.style.SUCCESS("Initial Superuser created."))
