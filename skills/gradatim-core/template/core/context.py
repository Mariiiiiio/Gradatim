from functools import lru_cache

from django.apps import apps
from django.conf import settings
from django.template import TemplateDoesNotExist
from django.template.loader import get_template

from core.auth import has_role, role_of
from core.registry import get_domain


@lru_cache(maxsize=1)
def module_layouts() -> tuple[str, ...]:
    """`<module>/_layout.html` of each installed module that ships one; base.html includes them."""
    found = []
    for m in settings.GRADATIM_MODULES:
        try:
            get_template(f"{m}/_layout.html")
        except TemplateDoesNotExist:
            continue
        found.append(f"{m}/_layout.html")
    return tuple(found)


def gradatim(request):
    user = getattr(request, "user", None)
    dom = get_domain()
    return {
        "module_nav": module_nav(user),
        "role": role_of(user) if user is not None else None,
        "can_edit": user is not None and has_role(user, "editor"),
        "is_admin": user is not None and has_role(user, "admin"),
        "domain_title": dom.title.get("en") or next(iter(dom.title.values()), dom.name),
        "module_layouts": module_layouts(),
    }


def module_nav(user) -> list[tuple[str, str]]:
    """Header links that optional apps declare as `nav = (label, url_name, role)` on their AppConfig."""
    if user is None:
        return []
    return [(cfg.nav[0], cfg.nav[1]) for cfg in apps.get_app_configs()
            if getattr(cfg, "nav", None) and has_role(user, cfg.nav[2])]
