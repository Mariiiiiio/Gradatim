"""The assistant over HTTP: who may ask, how they authenticate, the widget, and the external token track."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import skipIf, skipUnless

from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client, override_settings

from assistant.models import QuestionLog
from gradatim.modules import ASSISTANT_EXTERNAL
from verify.test_readonly_assistant import ReadOnlyCase

KEY = "not-a-real-key"
URL = "/api/assistant/ask"


def body(question):
    return {"data": json.dumps({"question": question}), "content_type": "application/json"}


@override_settings(ASSISTANT_API_KEY=KEY)
class AskAuthTest(ReadOnlyCase):
    def setUp(self):
        super().setUp()
        self.viewer = User.objects.create_user("viewer", password="pw-viewer-1")

    def test_no_session_and_no_key_gets_json_401_not_a_redirect(self):
        r = self.client.post(URL, **body(f"upstream of {self.down}"))
        self.assertEqual((r.status_code, r.json()["error"]), (401, "authentication required"))
        self.assertFalse(r.has_header("Location"))
        self.assertFalse(QuestionLog.objects.exists())

    def test_wrong_key_gets_401(self):
        for key in ["wrong", KEY + "x", KEY[:-1], ""]:
            with self.subTest(key=key):
                r = self.client.post(URL, HTTP_X_API_KEY=key, **body(f"upstream of {self.down}"))
                self.assertEqual(r.status_code, 401)

    def test_key_in_the_query_string_is_ignored(self):
        for qs in [f"?api_key={KEY}", f"?key={KEY}", f"?X-Api-Key={KEY}"]:
            with self.subTest(qs=qs):
                self.assertEqual(self.client.post(URL + qs, **body(f"upstream of {self.down}")).status_code, 401)

    def test_right_key_answers_without_csrf_and_is_logged_as_api(self):
        strict = Client(enforce_csrf_checks=True)
        r = strict.post(URL, HTTP_X_API_KEY=KEY, **body(f"upstream of {self.down}"))
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()
        self.assertEqual({k for k in data}, {"status", "intent", "speech", "lang", "blocks", "data", "truncated",
                                             "total"})
        self.assertEqual((data["status"], data["intent"], data["data"]["paths"]),
                         ("ok", "path", [[self.up, self.down]]))
        row = QuestionLog.objects.get()
        self.assertEqual((row.actor, row.channel, row.intent, row.status), ("api-key", "api", "path", "ok"))
        self.assertGreaterEqual(row.latency_ms, 0)

    @override_settings(ASSISTANT_API_KEY="")
    def test_no_configured_key_means_no_key_works(self):
        self.assertEqual(self.client.post(URL, HTTP_X_API_KEY="", **body("x")).status_code, 401)

    def test_session_callers_must_pass_csrf(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.viewer)
        r = strict.post(URL, **body(f"impact of {self.up}"))
        self.assertEqual((r.status_code, r.json()["error"]), (403, "CSRF check failed"))
        page = strict.get("/")
        token = page.cookies[settings.CSRF_COOKIE_NAME].value
        r = strict.post(URL, HTTP_X_CSRFTOKEN=token, **body(f"{self.up}的下游"))
        self.assertEqual(r.status_code, 200, r.content)
        data = r.json()
        self.assertEqual((data["status"], data["lang"], data["data"]["descendants"]), ("ok", "zh-TW", [self.down]))
        self.assertIn(self.up, data["speech"])
        self.assertIn(settings.SESSION_COOKIE_NAME, r.cookies, "the session is still saved on this request")

    def test_bad_requests(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(URL).status_code, 405)
        self.assertEqual(self.client.post(URL, **body("   ")).status_code, 400)
        self.assertEqual(self.client.post(URL, **body("x" * 501)).status_code, 400)
        self.assertEqual(self.client.post(URL, data="not json", content_type="application/json").status_code, 400)
        r = self.client.post(URL, {"question": f"show {self.up}"})
        self.assertEqual((r.status_code, r.json()["status"]), (200, "ok"))


class WidgetTest(ReadOnlyCase):
    def test_widget_is_in_the_layout_for_signed_in_users_only(self):
        self.assertNotContains(self.client.get("/login/"), 'id="gradatim-assistant"')
        self.client.force_login(User.objects.create_user("viewer", password="pw-viewer-1"))
        page = self.client.get("/")
        self.assertContains(page, 'id="gradatim-assistant"')
        self.assertContains(page, 'data-endpoint="/api/assistant/ask"')
        self.assertContains(page, "assistant/widget.js")
        self.assertEqual(self.client.get("/static/assistant/widget.js").status_code, 200)


class _TokenStub(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        _TokenStub.seen.append((self.headers.get("Authorization"), json.loads(self.rfile.read(length) or b"{}")))
        payload = json.dumps({"conversationId": "c-1", "token": "short-lived-token", "expires_in": 1800}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


@skipUnless(ASSISTANT_EXTERNAL, "external chat track not generated")
class DirectLineTokenTest(ReadOnlyCase):
    URL = "/api/assistant/directline-token"

    def setUp(self):
        super().setUp()
        self.server = HTTPServer(("127.0.0.1", 0), _TokenStub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.stub = f"http://127.0.0.1:{self.server.server_port}/tokens/generate"
        _TokenStub.seen = []

    def test_requires_a_session(self):
        self.assertEqual(self.client.get(self.URL).status_code, 401)

    @override_settings(DIRECTLINE_SECRET="")
    def test_unconfigured_is_503_json(self):
        self.client.force_login(User.objects.create_user("viewer", password="pw-viewer-1"))
        r = self.client.get(self.URL)
        self.assertEqual((r.status_code, r.json()["error"]), (503, "external chat is not configured"))

    def test_exchanges_the_secret_server_side_and_never_returns_it(self):
        user = User.objects.create_user("viewer", password="pw-viewer-1")
        self.client.force_login(user)
        with override_settings(DIRECTLINE_SECRET="server-side-secret", DIRECTLINE_TOKEN_URL=self.stub):
            r = self.client.get(self.URL)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json(), {"token": "short-lived-token", "expires_in": 1800, "conversationId": "c-1"})
        self.assertNotIn(b"server-side-secret", r.content)
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(_TokenStub.seen, [("Bearer server-side-secret", {"user": {"id": f"dl_{user.pk}"}})])

    def test_upstream_failure_is_502(self):
        self.client.force_login(User.objects.create_user("viewer", password="pw-viewer-1"))
        with override_settings(DIRECTLINE_SECRET="s", DIRECTLINE_TOKEN_URL="http://127.0.0.1:9/none"):
            self.assertEqual(self.client.get(self.URL).status_code, 502)


@skipIf(ASSISTANT_EXTERNAL, "external chat track generated")
class ClosedNetworkTest(ReadOnlyCase):
    def test_no_token_endpoint_without_the_external_track(self):
        self.client.force_login(User.objects.create_user("viewer", password="pw-viewer-1"))
        self.assertEqual(self.client.get("/api/assistant/directline-token").status_code, 404)
