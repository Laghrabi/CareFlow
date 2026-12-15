from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("organizations", "0004_normalize_department_compatibility_fields"),
    ]

    operations = [
        migrations.DeleteModel(name="RolePermission"),
    ]
