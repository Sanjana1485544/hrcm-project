from django.db import migrations


def create_role(apps, schema_editor):
    apps.get_model("auth", "Group").objects.get_or_create(name="Demo")


class Migration(migrations.Migration):
    dependencies = [("access", "0003_careassignment")]

    operations = [migrations.RunPython(create_role, migrations.RunPython.noop)]
