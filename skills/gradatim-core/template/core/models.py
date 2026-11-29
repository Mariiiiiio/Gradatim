from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Node(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active"
        INACTIVE = "inactive"

    node_id = models.CharField(max_length=255, primary_key=True)
    code = models.CharField(max_length=191, db_index=True)
    category = models.CharField(max_length=64, db_index=True)
    zone = models.CharField(max_length=191, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    attrs = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.node_id


class Edge(models.Model):
    parent = models.ForeignKey(Node, on_delete=models.PROTECT, related_name="child_edges")
    child = models.ForeignKey(Node, on_delete=models.PROTECT, related_name="parent_edges")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["parent", "child"], name="edge_unique_pair"),
            models.CheckConstraint(condition=~Q(parent=F("child")), name="edge_no_self_loop"),
        ]

    def __str__(self):
        return f"{self.parent_id} -> {self.child_id}"


class ChangeLog(models.Model):
    class Entity(models.TextChoices):
        NODE = "node"
        EDGE = "edge"
        BATCH = "batch"

    class Action(models.TextChoices):
        CREATE = "create"
        UPDATE = "update"
        DELETE = "delete"
        BULK = "bulk"

    group_key = models.CharField(max_length=64, db_index=True)
    entity = models.CharField(max_length=8, choices=Entity.choices)
    entity_id = models.CharField(max_length=520)
    action = models.CharField(max_length=8, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    actor = models.CharField(max_length=150)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-id"]


class Profile(models.Model):
    class Role(models.TextChoices):
        VIEWER = "viewer"
        EDITOR = "editor"
        ADMIN = "admin"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=8, choices=Role.choices, default=Role.VIEWER)

    def __str__(self):
        return f"{self.user} ({self.role})"
