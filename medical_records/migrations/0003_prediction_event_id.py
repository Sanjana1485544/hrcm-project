from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("medical_records", "0002_medical_history_name")]

    operations = [
        migrations.AddField(
            model_name="claimprediction",
            name="event_id",
            field=models.UUIDField(blank=True, editable=False, null=True, unique=True),
        ),
    ]
