from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """Register CareFlow's Accounts application with Django."""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'
