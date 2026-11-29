from django.db import models


class QuestionLog(models.Model):
    """One row per question asked, written on the default connection after the read-only scope ends."""

    class Channel(models.TextChoices):
        WEB = "web"
        API = "api"

    actor = models.CharField(max_length=150)
    channel = models.CharField(max_length=8, choices=Channel.choices)
    question = models.CharField(max_length=500)
    intent = models.CharField(max_length=16)
    status = models.CharField(max_length=16)
    latency_ms = models.PositiveIntegerField()
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-id"]
