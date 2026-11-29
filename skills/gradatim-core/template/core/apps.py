from django.apps import AppConfig
from django.conf import settings
from django.core import checks


class CoreConfig(AppConfig):
    name = "core"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        checks.register(shared_cache_check)
        checks.register(domain_check)


def shared_cache_check(app_configs=None, **kwargs):
    backend = settings.CACHES["default"]["BACKEND"]
    if not settings.DEBUG and backend.endswith("LocMemCache"):
        return [checks.Warning(
            "The default cache is process-local (LocMemCache) while DEBUG is off.",
            hint="Graph version bumps from one worker never reach another; set CACHE_URL to redis://... or db.",
            id="core.W001",
        )]
    return []


def domain_check(app_configs=None, **kwargs):
    from core.domain import DomainError
    from core.registry import get_domain
    try:
        get_domain()
    except (DomainError, OSError) as e:
        return [checks.Error(f"domain config {settings.GRADATIM_DOMAIN}: {e}", id="core.E001")]
    return []
