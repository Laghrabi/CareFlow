from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0011_remove_user_phone_number_user_show_phone_number"),
    ]

    operations = [
        migrations.RemoveField(model_name="user", name="status"),
    ]
