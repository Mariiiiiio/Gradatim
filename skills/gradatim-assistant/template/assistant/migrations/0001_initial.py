from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="QuestionLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("actor", models.CharField(max_length=150)),
                ("channel", models.CharField(choices=[("web", "Web"), ("api", "Api")], max_length=8)),
                ("question", models.CharField(max_length=500)),
                ("intent", models.CharField(max_length=16)),
                ("status", models.CharField(max_length=16)),
                ("latency_ms", models.PositiveIntegerField()),
                ("at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={"ordering": ["-id"]},
        ),
    ]
