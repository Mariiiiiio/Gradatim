import uuid

from django.db import models


class Job(models.Model):
    class Kind(models.TextChoices):
        IMPORT = "import"
        EXPORT = "export"

    class Status(models.TextChoices):
        PENDING = "pending"
        CLEANING = "cleaning"
        IMPORTING = "importing"
        VALIDATING = "validating"
        EXPORTING = "exporting"
        DONE = "done"
        FAILED = "failed"
        CANCELLED = "cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    options = models.JSONField(default=dict, blank=True)
    cancel_requested = models.BooleanField(default=False)
    progress = models.PositiveSmallIntegerField(default=0)
    message = models.CharField(max_length=255, blank=True)
    input_name = models.CharField(max_length=255, blank=True)
    input_path = models.CharField(max_length=500, blank=True)
    output_path = models.CharField(max_length=500, blank=True)
    counts = models.JSONField(default=dict, blank=True)
    health_before = models.JSONField(null=True, blank=True)
    health_after = models.JSONField(null=True, blank=True)
    group_key = models.CharField(max_length=64, blank=True)
    error = models.TextField(blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    worker = models.CharField(max_length=100, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    created_by = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.kind} {self.id} ({self.status})"

    @property
    def is_running(self) -> bool:
        return self.status in RUNNING

    @property
    def is_finished(self) -> bool:
        return self.status in FINISHED


S = Job.Status
STAGES = {Job.Kind.IMPORT: (S.CLEANING, S.IMPORTING, S.VALIDATING), Job.Kind.EXPORT: (S.EXPORTING,)}
RUNNING = frozenset({S.CLEANING, S.IMPORTING, S.VALIDATING, S.EXPORTING})
FINISHED = frozenset({S.DONE, S.FAILED, S.CANCELLED})
# Every legal status change. A running job may also go back to PENDING when its worker is reaped.
TRANSITIONS = {
    S.PENDING: {S.CLEANING, S.EXPORTING, S.CANCELLED, S.FAILED},
    S.CLEANING: {S.IMPORTING, S.PENDING, S.FAILED, S.CANCELLED},
    S.IMPORTING: {S.VALIDATING, S.PENDING, S.FAILED, S.CANCELLED},
    S.VALIDATING: {S.DONE, S.PENDING, S.FAILED, S.CANCELLED},
    S.EXPORTING: {S.DONE, S.PENDING, S.FAILED, S.CANCELLED},
    S.DONE: set(),
    S.FAILED: set(),
    S.CANCELLED: set(),
}


class JobIssue(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="issues")
    row = models.PositiveIntegerField(null=True, blank=True)
    column = models.CharField(max_length=120, blank=True)
    code = models.CharField(max_length=40)
    severity = models.CharField(max_length=8)
    message = models.TextField()

    class Meta:
        ordering = ["id"]
