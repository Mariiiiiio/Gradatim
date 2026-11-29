from django.contrib import admin

from ingest.models import Job


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("id", "kind", "status", "progress", "created_by", "created_at", "worker")
    list_filter = ("kind", "status")
    readonly_fields = [f.name for f in Job._meta.fields]
