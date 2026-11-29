"""HTTP surface of the assistant: the ask endpoint and the optional Direct Line token exchange."""
import hmac
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from assistant import service

log = logging.getLogger(__name__)


def _json(data, status=200):
    return JsonResponse(data, status=status, encoder=DjangoJSONEncoder, json_dumps_params={"ensure_ascii": False})


def _caller(request):
    """(actor, channel) for an authenticated caller, or an error response.

    An `X-Api-Key` header selects key auth, which skips CSRF because no browser cookie is involved.
    Otherwise the session must be logged in and pass the normal CSRF check. A key in the query string
    is never read.
    """
    key = request.headers.get("X-Api-Key")
    if key is not None:
        expected = settings.ASSISTANT_API_KEY
        if expected and hmac.compare_digest(key.encode(), expected.encode()):
            return ("api-key", "api"), None
        return None, _json({"error": "invalid API key"}, 401)
    if not request.user.is_authenticated:
        return None, _json({"error": "authentication required"}, 401)
    if CsrfViewMiddleware(lambda r: None).process_view(request, None, (), {}) is not None:
        return None, _json({"error": "CSRF check failed"}, 403)
    return (request.user.get_username(), "web"), None


def _question(request) -> str:
    if request.content_type == "application/json":
        try:
            body = json.loads(request.body or b"{}")
        except ValueError:
            return ""
        q = body.get("question", "") if isinstance(body, dict) else ""
    else:
        q = request.POST.get("question", "")
    return q.strip() if isinstance(q, str) else ""


@csrf_exempt
@require_POST
@never_cache
def ask(request):
    who, denied = _caller(request)
    if denied:
        return denied
    q = _question(request)
    if not q:
        return _json({"error": "send a non-empty 'question'"}, 400)
    if len(q) > service.MAX_QUESTION:
        return _json({"error": f"question is longer than {service.MAX_QUESTION} characters"}, 400)
    result = service.ask(q, *who)
    return _json(result.as_dict(), 500 if result.status is service.Status.ERROR else 200)


@require_GET
@never_cache
def directline_token(request):
    """Exchange the server-side Direct Line secret for a short-lived conversation token."""
    secret = settings.DIRECTLINE_SECRET
    if not secret:
        return _json({"error": "external chat is not configured"}, 503)
    body = json.dumps({"user": {"id": f"dl_{request.user.pk}"}}).encode()
    req = urllib.request.Request(settings.DIRECTLINE_TOKEN_URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {secret}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            issued = json.loads(resp.read())
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        log.warning("direct line token exchange failed: %s", e)
        return _json({"error": "external chat is unavailable"}, 502)
    if not isinstance(issued, dict) or not issued.get("token"):
        return _json({"error": "external chat is unavailable"}, 502)
    return _json({k: issued[k] for k in ("token", "expires_in", "conversationId") if k in issued})
