from django.apps import AppConfig


class OrganizationsConfig(AppConfig):
    """Register CareFlow's Organizations application with Django."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "organizations"
