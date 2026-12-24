from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("medical_records", "0001_initial")]

    operations = [
        migrations.AlterModelOptions(name="medicalhistory", options={"verbose_name_plural": "medical histories"}),
    ]
