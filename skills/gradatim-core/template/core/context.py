from core.auth import has_role, role_of
from core.registry import get_domain


def gradatim(request):
    user = getattr(request, "user", None)
    dom = get_domain()
    return {
        "role": role_of(user) if user is not None else None,
        "can_edit": user is not None and has_role(user, "editor"),
        "is_admin": user is not None and has_role(user, "admin"),
        "domain_title": dom.title.get("en") or next(iter(dom.title.values()), dom.name),
    }
