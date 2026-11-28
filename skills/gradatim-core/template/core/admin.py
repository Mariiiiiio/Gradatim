from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User

from core.models import ChangeLog, Profile


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False


class GradatimUserAdmin(UserAdmin):
    inlines = [ProfileInline]


admin.site.unregister(User)
admin.site.register(User, GradatimUserAdmin)


@admin.register(ChangeLog)
class ChangeLogAdmin(admin.ModelAdmin):
    list_display = ("at", "actor", "entity", "entity_id", "action", "group_key")
    list_filter = ("entity", "action")
    search_fields = ("entity_id", "group_key", "actor")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
