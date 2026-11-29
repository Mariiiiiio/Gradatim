"""The assistant's three read-only layers: the database account, the scoped router, and the refusal."""
from io import StringIO

from django.contrib.auth.models import User
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.db import DatabaseError, connections
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

from assistant import service
from assistant.models import QuestionLog
from assistant.readonly import ReadOnlyViolation, readonly_scope
from core import services
from core.graph import bump_version
from core.models import ChangeLog, Edge, Node
from core.registry import get_domain

ZONE = "T1"
PERMISSION_DENIED = {"42501", 1142, 1044}


def top_and_leaf():
    cats = sorted(get_domain().categories, key=lambda c: c.level)
    return cats[0].key, cats[-1].key


def nid(code, category, zone=ZONE):
    return get_domain().compose_id(code, zone, category)


def spec(code, category, zone=ZONE):
    return {"code": code, "zone": zone, "category": category, "attrs": {}}


def db_error_code(exc):
    """MySQL's errno, or PostgreSQL's SQLSTATE, of the driver error behind a Django DatabaseError."""
    cause = exc.__cause__
    if cause is not None and cause.args and isinstance(cause.args[0], int):
        return cause.args[0]
    return getattr(cause, "sqlstate", None)


class ReadOnlyCase(TransactionTestCase):
    databases = {"default", "assistant_ro"}
    sample = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        call_command("setup_readonly_role", stdout=StringIO())
        cls.addClassCleanup(connections["assistant_ro"].close)

    def setUp(self):
        bump_version()
        self.top, self.leaf = top_and_leaf()
        self.up, self.down = nid("UP", self.top), nid("DOWN", self.leaf)
        if not self.sample:
            return
        services.bulk_load([spec("UP", self.top), spec("DOWN", self.leaf)],
                           [(self.up, self.down)], actor="tester", audit="full")

    def counts(self):
        return Node.objects.count(), Edge.objects.count(), ChangeLog.objects.count()


class DatabaseAccountTest(ReadOnlyCase):
    def test_the_database_refuses_writes_from_the_readonly_account(self):
        ro = connections["assistant_ro"]
        q = ro.ops.quote_name
        node, edge = q(Node._meta.db_table), q(Edge._meta.db_table)
        before = self.counts()
        with ro.cursor() as c:
            c.execute(f"SELECT COUNT(*) FROM {node}")
            self.assertEqual(c.fetchone()[0], 2, "the readonly account reads the same rows")
        attempts = {
            "insert": (f"INSERT INTO {node} ({q('node_id')}, {q('code')}, {q('category')}, {q('zone')}, "
                       f"{q('status')}, {q('attrs')}, {q('created_at')}, {q('updated_at')}) "
                       "VALUES (%s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
                       [nid("NEW", self.top), "NEW", self.top, ZONE, "active", "{}"]),
            "update": (f"UPDATE {node} SET {q('status')} = %s", ["inactive"]),
            "delete": (f"DELETE FROM {edge}", None),
            "create": ("CREATE TABLE ro_probe (x INTEGER)", None),
        }
        for name, (sql, params) in attempts.items():
            with self.subTest(statement=name):
                with self.assertRaises(DatabaseError) as caught, ro.cursor() as c:
                    c.execute(sql, params)
                self.assertIn(db_error_code(caught.exception), PERMISSION_DENIED, caught.exception)
        self.assertEqual(self.counts(), before)
        self.assertEqual(Node.objects.get(pk=self.up).status, "active")

    def test_setup_is_idempotent(self):
        out = StringIO()
        call_command("setup_readonly_role", stdout=out)
        call_command("setup_readonly_role", stdout=out)
        self.assertEqual(out.getvalue().count("is refused writes"), 2)


class ScopedRouterTest(ReadOnlyCase):
    def test_orm_writes_raise_inside_the_scope_and_sessions_still_save(self):
        before = self.counts()
        user = User.objects.create_user("scoped", password="pw-scoped-1")
        with readonly_scope():
            for name, write in {
                "create": lambda: Node.objects.create(node_id=nid("X", self.top), code="X", category=self.top,
                                                      zone=ZONE),
                "update": lambda: Node.objects.filter(pk=self.up).update(status="inactive"),
                "delete": lambda: Edge.objects.all().delete(),
                "service": lambda: services.unlink(self.up, self.down, actor="scoped"),
            }.items():
                with self.subTest(write=name), self.assertRaises(ReadOnlyViolation):
                    write()
            session = SessionStore()
            session["probe"] = 1
            session.create()
            user.last_name = "still-writable"
            user.save()
            QuestionLog.objects.create(actor="scoped", channel="web", question="q", intent="search", status="ok",
                                       latency_ms=0)
            self.assertEqual(Node.objects.filter(pk=self.up).count(), 1)
        self.assertEqual(self.counts(), before)
        self.assertTrue(Session.objects.filter(pk=session.session_key).exists())
        self.assertEqual(User.objects.get(pk=user.pk).last_name, "still-writable")
        services.unlink(self.up, self.down, actor="outside")
        self.assertFalse(Edge.objects.exists(), "writes work again once the scope ends")

    def test_assistant_reads_run_on_the_readonly_account(self):
        ro, default = CaptureQueriesContext(connections["assistant_ro"]), CaptureQueriesContext(connections["default"])
        with ro, default:
            result = service.ask(f"change log of {self.up}", actor="tester", channel="web")
        self.assertEqual((result.status, result.total), (service.Status.OK, 2), "the node row and its edge row")
        self.assertTrue(any(ChangeLog._meta.db_table in q["sql"] for q in ro.captured_queries))
        core_tables = [m._meta.db_table for m in (Node, Edge, ChangeLog)]
        on_default = [q["sql"] for q in default.captured_queries if any(t in q["sql"] for t in core_tables)]
        self.assertEqual(on_default, [])
        self.assertTrue(QuestionLog.objects.filter(intent="change_log", status="ok").exists())


class RefusalTest(ReadOnlyCase):
    def test_a_write_question_is_refused_before_any_query_and_changes_nothing(self):
        before = self.counts()
        self.client.force_login(User.objects.create_user("asker", password="pw-asker-1"))
        for q in [f"delete {self.up}", f"刪除{self.up}", f"unlink {self.up} from {self.down}", "匯入資料"]:
            with self.subTest(q=q):
                ro = CaptureQueriesContext(connections["assistant_ro"])
                with ro:
                    r = self.client.post("/api/assistant/ask", {"question": q}, content_type="application/json")
                body = r.json()
                self.assertEqual((r.status_code, body["status"], body["intent"]), (200, "refused", "write"))
                self.assertEqual(len(ro.captured_queries), 0)
        self.assertEqual(self.counts(), before)
        logged = list(QuestionLog.objects.filter(intent="write").values_list("status", "channel", "actor"))
        self.assertEqual(logged, [("refused", "web", "asker")] * 4)
