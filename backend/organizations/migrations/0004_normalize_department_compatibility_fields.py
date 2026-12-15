from django.db import migrations
from django.db.models import Q


def normalize_department_compatibility_fields(apps, schema_editor):
    Department = apps.get_model("organizations", "Department")
    Department.objects.using(schema_editor.connection.alias).filter(
        Q(is_active=False) | Q(accepts_new_tasks=False)
    ).update(
        is_active=True,
        accepts_new_tasks=True,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0003_department_unique_department_name_ci"),
    ]

    operations = [
        migrations.RunPython(normalize_department_compatibility_fields),
    ]
