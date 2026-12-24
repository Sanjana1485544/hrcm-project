from django.db import migrations, models


def pk():
    return models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="AuditEvent",
            fields=[
                ("id", pk()),
                ("at", models.DateTimeField(auto_now_add=True)),
                ("request_id", models.CharField(max_length=64)),
                ("user_id", models.BigIntegerField(null=True)),
                ("username", models.CharField(blank=True, max_length=150)),
                ("method", models.CharField(max_length=10)),
                ("path", models.CharField(max_length=300)),
                ("status", models.PositiveSmallIntegerField()),
                ("milliseconds", models.PositiveIntegerField()),
            ],
            options={
                "indexes": [
                    models.Index(fields=["user_id", "at"], name="audit_user_at"),
                    models.Index(fields=["path", "at"], name="audit_path_at"),
                ],
            },
        ),
        migrations.CreateModel(
            name="IdempotencyRecord",
            fields=[
                ("id", pk()),
                ("user_id", models.BigIntegerField()),
                ("resource", models.CharField(max_length=50)),
                ("key", models.CharField(max_length=100)),
                ("fingerprint", models.CharField(max_length=64)),
                ("status", models.PositiveSmallIntegerField(default=0)),
                ("body", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("user_id", "resource", "key"), name="one_result_per_key"),
                ],
            },
        ),
    ]
