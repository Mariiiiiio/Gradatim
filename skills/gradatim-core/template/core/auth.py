"""Login and role guards that answer HTMX and API requests in a form they can act on."""
import json
from functools import wraps
from urllib.parse import quote

from django.conf import settings
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect

ROLE_RANK = {"viewer": 1, "editor": 2, "admin": 3}
PUBLIC_PREFIXES = ("/login/", "/static/", "/admin/", "/healthz")


def role_of(user) -> str | None:
    if not user.is_authenticated:
        return None
    if user.is_superuser:
        return "admin"
    profile = getattr(user, "profile", None)
    return profile.role if profile else "viewer"


def has_role(user, role: str) -> bool:
    r = role_of(user)
    return r is not None and ROLE_RANK[r] >= ROLE_RANK[role]


def is_htmx(request) -> bool:
    return request.headers.get("HX-Request") == "true"


def is_api(request) -> bool:
    return request.path.startswith("/api/")


def toast(message: str, level: str = "error") -> str:
    return json.dumps({"toast": {"message": message, "level": level}})


class LoginRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (request.user.is_authenticated or request.path.startswith(PUBLIC_PREFIXES)
                or request.path in settings.GRADATIM_SELF_AUTHENTICATED_PATHS):
            return self.get_response(request)
        if is_api(request):
            return JsonResponse({"error": "authentication required"}, status=401)
        if is_htmx(request):
            back = request.headers.get("HX-Current-URL") or request.get_full_path()
            resp = HttpResponse(status=401)
            resp["HX-Redirect"] = f"{settings.LOGIN_URL}?next={quote(back, safe='/:?=&')}"
            return resp
        return redirect(f"{settings.LOGIN_URL}?next={quote(request.get_full_path())}")


def require_role(role: str):
    def deco(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if has_role(request.user, role):
                return view(request, *args, **kwargs)
            msg = f"This action needs the {role} role."
            if is_api(request):
                return JsonResponse({"error": msg}, status=403)
            if is_htmx(request):
                resp = HttpResponse(status=403)
                resp["HX-Trigger"] = toast(msg)
                return resp
            return HttpResponseForbidden(msg)
        return wrapped
    return deco
