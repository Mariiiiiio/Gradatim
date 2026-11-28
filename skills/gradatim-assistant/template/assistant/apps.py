from django.apps import AppConfig
from django.conf import settings
from django.core import checks


class AssistantConfig(AppConfig):
    name = "assistant"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        checks.register(readonly_account_check)


def readonly_account_check(app_configs=None, **kwargs):
    from assistant.conf import READONLY_ALIAS

    ro = settings.DATABASES.get(READONLY_ALIAS)
    if ro is None:
        return [checks.Error(f"DATABASES has no {READONLY_ALIAS!r} alias", hint="assistant.conf.configure was not applied",
                             id="assistant.E001")]
    if ro["USER"] == settings.DATABASES["default"]["USER"]:
        return [checks.Error(
            "The assistant's read-only alias uses the same account as the default connection.",
            hint="Set ASSISTANT_DB_USER to a separate account, then run manage.py setup_readonly_role.",
            id="assistant.E002")]
    if not ro["PASSWORD"]:
        return [checks.Warning(
            "ASSISTANT_DB_PASSWORD is empty; the assistant cannot connect to its read-only account.",
            hint="Set ASSISTANT_DB_PASSWORD, then run manage.py setup_readonly_role.",
            id="assistant.W001")]
    return []
