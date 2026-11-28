from django.contrib import admin

from assistant.models import QuestionLog


@admin.register(QuestionLog)
class QuestionLogAdmin(admin.ModelAdmin):
    list_display = ("at", "actor", "channel", "intent", "status", "latency_ms", "question")
    list_filter = ("channel", "intent", "status")
    search_fields = ("question", "actor")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
