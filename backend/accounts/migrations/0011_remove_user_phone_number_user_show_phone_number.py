from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0010_move_department_models_to_organizations"),
    ]

    operations = [
        migrations.RemoveField(model_name="user", name="phone_number"),
        migrations.RemoveField(model_name="user", name="show_phone_number"),
    ]
