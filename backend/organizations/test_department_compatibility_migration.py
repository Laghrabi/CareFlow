from datetime import timedelta
from itertools import product
from types import SimpleNamespace

from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.test import TestCase
from django.utils import timezone


class DepartmentCompatibilityMigrationTests(TestCase):
    def test_normalizes_all_flag_combinations_without_changing_department_data(self):
        loader = MigrationLoader(None)
        before_migration = ("organizations", "0003_department_unique_department_name_ci")
        migration = loader.get_migration(
            "organizations", "0004_normalize_department_compatibility_fields"
        )
        apps = loader.project_state([before_migration]).apps
        Department = apps.get_model("organizations", "Department")
        departments = Department.objects.using(connection.alias)
        combinations = list(product((False, True), repeat=2))
        timestamp = timezone.now() - timedelta(days=1)

        for index, (is_active, accepts_new_tasks) in enumerate(combinations):
            department = departments.create(
                name=f"Department {index}",
                description=f"Description {index}",
                is_active=is_active,
                accepts_new_tasks=accepts_new_tasks,
            )
            departments.filter(pk=department.pk).update(
                created_at=None if index == 0 else timestamp,
                updated_at=None if index == 1 else timestamp + timedelta(hours=index),
            )

        records = departments.order_by("pk")
        before = list(records.values())
        self.assertEqual(
            [(row["is_active"], row["accepts_new_tasks"]) for row in before],
            combinations,
        )
        expected = [
            dict(row, is_active=True, accepts_new_tasks=True) for row in before
        ]

        normalize = migration.operations[0].code
        schema_editor = SimpleNamespace(connection=connection)
        normalize(apps, schema_editor)
        after = list(records.values())
        self.assertEqual(after, expected)

        normalize(apps, schema_editor)
        self.assertEqual(list(records.values()), after)
