"""Behaviour of the core guardrails, driven through services, the graph API and HTTP."""
import json
import os
import subprocess
import sys

from django.conf import settings
from django.contrib.auth.models import User
from django.core import checks
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from core import services
from core.graph import GraphStore, bump_version, get_graph
from core.integrity import find_cycles
from core.models import ChangeLog, Edge, Node, Profile
from core.registry import get_domain

ZONE = "T1"


def ordered_categories():
    cats = sorted(get_domain().categories, key=lambda c: c.level)
    return cats[0].key, cats[-1].key


def nid(code, category, zone=ZONE):
    return get_domain().compose_id(code, zone, category)


def spec(code, category, zone=ZONE, **attrs):
    return {"code": code, "zone": zone, "category": category, "attrs": attrs}


class GraphCase(TestCase):
    def setUp(self):
        self.top, self.leaf = ordered_categories()

    def commit(self):
        return self.captureOnCommitCallbacks(execute=True)

    def load(self, nodes, edges, audit="full"):
        with self.commit():
            return services.bulk_load(nodes, [(nid(*p), nid(*c)) for p, c in edges], actor="tester", audit=audit)

    def chain(self, n, prefix="C"):
        codes = [f"{prefix}{i:04d}" for i in range(n)]
        self.load([spec(c, self.top) for c in codes],
                  [((a, self.top), (b, self.top)) for a, b in zip(codes, codes[1:])])
        return [nid(c, self.top) for c in codes]


class WriteGuardTest(GraphCase):
    def test_cycle_is_refused_before_any_write(self):
        a, _, c = self.chain(3)
        edges, logs = Edge.objects.count(), ChangeLog.objects.count()
        with self.assertRaises(services.CycleError):
            services.link(c, a, actor="tester")
        self.assertEqual((Edge.objects.count(), ChangeLog.objects.count()), (edges, logs))

    def test_cycle_check_reaches_past_mysql_default_recursion_depth(self):
        ids = self.chain(1100)
        with self.assertRaises(services.CycleError):
            services.link(ids[-1], ids[0], actor="tester")
        self.assertTrue(services.link(ids[0], ids[-1], actor="tester"))

    def test_hierarchy_is_enforced_on_the_server(self):
        self.load([spec("UP", self.top), spec("DOWN", self.leaf)], [])
        with self.assertRaises(services.HierarchyError):
            services.link(nid("DOWN", self.leaf), nid("UP", self.top), actor="tester")
        self.assertFalse(Edge.objects.exists())
        self.assertTrue(services.link(nid("UP", self.top), nid("DOWN", self.leaf), actor="tester"))

    def test_bulk_load_refuses_cycles_and_hierarchy_before_writing(self):
        nodes = [spec("A", self.top), spec("B", self.top), spec("L", self.leaf)]
        with self.assertRaises(services.CycleError):
            self.load(nodes, [(("A", self.top), ("B", self.top)), (("B", self.top), ("A", self.top))])
        with self.assertRaises(services.HierarchyError):
            self.load(nodes, [(("L", self.leaf), ("A", self.top))])
        self.assertEqual((Node.objects.count(), ChangeLog.objects.count()), (0, 0))

    def test_ids_come_from_the_domain_rule(self):
        n = services.create_node(" X 1 ", "Z 9", self.leaf, actor="tester")
        self.assertEqual(n.node_id, get_domain().compose_id("X 1", "Z 9", self.leaf))


class AuditAndRestoreTest(GraphCase):
    def diamond(self):
        self.load([spec("R1", self.top), spec("R2", self.top), spec("M", self.top, note="keep"), spec("L", self.leaf)],
                  [(("R1", self.top), ("M", self.top)), (("R2", self.top), ("M", self.top)),
                   (("M", self.top), ("L", self.leaf))])
        return nid("R1", self.top), nid("R2", self.top), nid("M", self.top), nid("L", self.leaf)

    def test_every_write_records_actor_and_before_after(self):
        with self.commit():
            services.create_node("N1", ZONE, self.top, actor="alice", attrs={"k": 1})
            services.update_node(nid("N1", self.top), {"k": 2}, actor="bob")
        create, update = ChangeLog.objects.order_by("id")
        self.assertEqual((create.action, create.actor, create.before, create.after["attrs"]),
                         ("create", "alice", None, {"k": 1}))
        self.assertEqual((update.action, update.actor, update.before["attrs"], update.after["attrs"]),
                         ("update", "bob", {"k": 1}, {"k": 2}))

    def test_remove_then_restore_brings_back_node_and_edges(self):
        r1, r2, m, leaf = self.diamond()
        before = get_graph()
        snapshot = (before.ancestors(leaf), before.descendants(r1), dict(before.nodes[m].attrs))
        impact = services.remove_impact(m)
        self.assertEqual(impact.edges, sorted([(r1, m), (r2, m), (m, leaf)]))
        self.assertEqual((impact.new_roots, impact.cut_off), ([leaf], [leaf]))
        with self.commit():
            gk = services.remove_node(m, actor="tester")
        self.assertNotIn(m, get_graph())
        self.assertEqual(get_graph().ancestors(leaf), frozenset())
        self.assertEqual(set(ChangeLog.objects.filter(group_key=gk).values_list("entity", flat=True)),
                         {"node", "edge"})
        with self.commit():
            services.restore(gk, actor="tester")
        g = get_graph()
        self.assertEqual((g.ancestors(leaf), g.descendants(r1), dict(g.nodes[m].attrs)), snapshot)
        with self.commit():
            services.restore(gk, actor="tester")
        self.assertEqual((Node.objects.count(), Edge.objects.count()), (4, 3))

    def test_remove_impact_spares_nodes_another_root_still_reaches(self):
        r1, r2, m, leaf = self.diamond()
        with self.commit():
            services.link(r2, leaf, actor="tester")
        self.assertEqual(services.remove_impact(m).cut_off, [])

    def test_replace_moves_edges_and_restore_undoes_it(self):
        r1, r2, m, leaf = self.diamond()
        self.load([spec("M2", self.top)], [])
        m2 = nid("M2", self.top)
        impact = services.replace_impact(m, m2)
        self.assertTrue(impact.ok)
        self.assertEqual(sorted(new for _, new in impact.moves), sorted([(r1, m2), (r2, m2), (m2, leaf)]))
        with self.commit():
            gk = services.replace_node(m, m2, actor="tester")
        g = get_graph()
        self.assertEqual((g.parents[leaf], g.nodes[m].status), ((m2,), "inactive"))
        with self.commit():
            services.restore(gk, actor="tester")
        g = get_graph()
        self.assertEqual((g.parents[leaf], g.nodes[m].status, g.children.get(m2, ())), ((m,), "active", ()))

    def test_replace_is_blocked_when_it_would_create_a_cycle(self):
        a, b, c = self.chain(3)
        impact = services.replace_impact(b, c)
        self.assertFalse(impact.ok)
        with self.assertRaises(services.ServiceError):
            services.replace_node(b, c, actor="tester")

    def test_bulk_load_audit_modes(self):
        res = self.load([spec("A", self.top), spec("B", self.top)], [(("A", self.top), ("B", self.top))])
        self.assertEqual(ChangeLog.objects.filter(group_key=res.group_key).count(), 3)
        res = self.load([spec("C", self.top), spec("D", self.top)], [(("C", self.top), ("D", self.top))],
                        audit="summary")
        self.assertEqual(ChangeLog.objects.filter(group_key=res.group_key).count(), 1)
        with self.assertRaises(services.RestoreError):
            services.restore(res.group_key, actor="tester")

    def test_restoring_a_full_bulk_load_removes_what_it_added(self):
        res = self.load([spec("A", self.top), spec("B", self.top)], [(("A", self.top), ("B", self.top))])
        with self.commit():
            services.restore(res.group_key, actor="tester")
        self.assertEqual((Node.objects.count(), Edge.objects.count()), (0, 0))


class SnapshotTest(GraphCase):
    def test_a_write_invalidates_every_other_snapshot_holder(self):
        web, worker = GraphStore(), GraphStore()
        web.get(), worker.get()
        with self.commit():
            services.create_node("NEW", ZONE, self.top, actor="tester")
        self.assertIn(nid("NEW", self.top), worker.get())
        self.assertIn(nid("NEW", self.top), web.get())

    def test_a_holder_keeps_its_snapshot_until_the_version_moves(self):
        holder = GraphStore()
        holder.get()
        Node.objects.create(node_id="raw-1", code="raw", category=self.top, zone=ZONE)
        self.assertNotIn("raw-1", holder.get())
        bump_version()
        self.assertIn("raw-1", holder.get())

    def test_parent_sets_are_complete_beyond_1024_bytes(self):
        parents = [f"PARENT-WITH-A-DELIBERATELY-LONG-CODE-{i:03d}" for i in range(80)]
        self.load([spec(p, self.top) for p in parents] + [spec("CHILD", self.leaf)],
                  [((p, self.top), ("CHILD", self.leaf)) for p in parents])
        groups = get_graph().child_groups([nid(p, self.top) for p in parents])
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0].parents, tuple(sorted(nid(p, self.top) for p in parents)))
        self.assertGreater(len(",".join(groups[0].parents)), 1024)

    def test_upstream_paths_report_truncation_and_total(self):
        layers = [[f"L{i}A", f"L{i}B"] for i in range(6)]
        nodes = [spec(c, self.top) for layer in layers for c in layer] + [spec("END", self.top)]
        edges = [((a, self.top), (b, self.top)) for up, down in zip(layers, layers[1:]) for a in up for b in down]
        edges += [((c, self.top), ("END", self.top)) for c in layers[-1]]
        self.load(nodes, edges)
        res = get_graph().upstream_paths(nid("END", self.top), limit=10)
        self.assertEqual((len(res.paths), res.total, res.truncated), (10, 64, True))
        full = get_graph().upstream_paths(nid("END", self.top), limit=64)
        self.assertEqual((len(set(full.paths)), full.truncated), (64, False))


class IntegrityCommandTest(GraphCase):
    def test_clean_graph_passes_and_bad_rows_fail(self):
        self.load([spec("UP", self.top), spec("DOWN", self.leaf)], [(("UP", self.top), ("DOWN", self.leaf))])
        call_command("integrity_check", stdout=open(os.devnull, "w"))
        Edge.objects.create(parent_id=nid("DOWN", self.leaf), child_id=nid("UP", self.top))
        self.assertEqual(find_cycles(), sorted([nid("UP", self.top), nid("DOWN", self.leaf)]))
        with self.assertRaises(CommandError) as ctx:
            call_command("integrity_check", stdout=open(os.devnull, "w"))
        self.assertEqual(ctx.exception.returncode, 1)


class CacheWarningTest(SimpleTestCase):
    LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    DB = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "gradatim_cache"}}

    def warnings(self):
        return [m.id for m in checks.run_checks() if m.id == "core.W001"]

    def test_process_local_cache_warns_when_debug_is_off(self):
        with override_settings(DEBUG=False, CACHES=self.LOCMEM):
            self.assertEqual(self.warnings(), ["core.W001"])
        with override_settings(DEBUG=False, CACHES=self.DB):
            self.assertEqual(self.warnings(), [])


class StartupTest(SimpleTestCase):
    def run_settings(self, **env):
        base = {k: v for k, v in os.environ.items() if k not in ("SECRET_KEY", "DEBUG")}
        code = "import django; django.setup(); from django.conf import settings; print(settings.DEBUG)"
        return subprocess.run([sys.executable, "-c", code], cwd=settings.BASE_DIR, capture_output=True, text=True,
                              env={**base, "DJANGO_SETTINGS_MODULE": "gradatim.settings", **env})

    def test_refuses_to_start_without_secret_key_when_debug_is_off(self):
        r = self.run_settings()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("SECRET_KEY", r.stderr)

    def test_debug_defaults_to_off(self):
        r = self.run_settings(SECRET_KEY="x")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "False"), r.stderr)


class HttpTest(GraphCase):
    HX = {"HTTP_HX_REQUEST": "true"}

    def setUp(self):
        super().setUp()
        self.load([spec("UP", self.top), spec("DOWN", self.leaf), spec("OTHER", self.leaf)],
                  [(("UP", self.top), ("DOWN", self.leaf))])
        self.up, self.down, self.other = nid("UP", self.top), nid("DOWN", self.leaf), nid("OTHER", self.leaf)
        self.viewer = User.objects.create_user("viewer", password="pw-viewer-1")
        self.editor = User.objects.create_user("editor", password="pw-editor-1")
        Profile.objects.create(user=self.viewer, role="viewer")
        Profile.objects.create(user=self.editor, role="editor")

    def test_login_page_is_public(self):
        self.assertEqual(self.client.get("/login/").status_code, 200)

    def test_unauthenticated_htmx_gets_401_with_hx_redirect(self):
        r = self.client.get("/search/?q=UP", HTTP_HX_CURRENT_URL="http://testserver/tree/", **self.HX)
        self.assertEqual(r.status_code, 401)
        self.assertTrue(r["HX-Redirect"].startswith("/login/?next="), r["HX-Redirect"])
        self.assertIn("/tree/", r["HX-Redirect"])

    def test_unauthenticated_page_redirects_and_api_gets_json_401(self):
        r = self.client.get("/tree/")
        self.assertEqual((r.status_code, r["Location"]), (302, "/login/?next=/tree/"))
        r = self.client.get("/api/graph/roots/")
        self.assertEqual((r.status_code, r.json()["error"]), (401, "authentication required"))

    def test_viewer_write_over_htmx_gets_403_toast_and_no_write(self):
        self.client.force_login(self.viewer)
        r = self.client.post(f"/node/{self.up}/link/", {"direction": "child", "other": self.other}, **self.HX)
        self.assertEqual(r.status_code, 403)
        self.assertIn("editor", json.loads(r["HX-Trigger"])["toast"]["message"])
        self.assertFalse(Edge.objects.filter(parent_id=self.up, child_id=self.other).exists())
        r = self.client.get("/api/graph/roots/")
        self.assertEqual(r.status_code, 200)

    def test_editor_writes_over_htmx_and_errors_come_back_as_toasts(self):
        self.client.force_login(self.editor)
        with self.commit():
            r = self.client.post(f"/node/{self.up}/link/", {"direction": "child", "other": self.other}, **self.HX)
        self.assertEqual((r.status_code, r["HX-Redirect"]), (204, f"/node/{self.up}/"))
        self.assertTrue(Edge.objects.filter(parent_id=self.up, child_id=self.other).exists())
        r = self.client.post(f"/node/{self.up}/link/", {"direction": "parent", "other": self.down}, **self.HX)
        self.assertEqual(r.status_code, 422)
        self.assertIn("cannot feed", json.loads(r["HX-Trigger"])["toast"]["message"])

    def test_pages_render_for_a_viewer(self):
        self.client.force_login(self.viewer)
        for url in ["/", "/search/?q=UP", "/tree/", f"/tree/children/?id={self.up}", f"/node/{self.up}/",
                    f"/node/{self.down}/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(f"/tree/children/?id={self.up}"), self.down)
        self.assertEqual(self.client.get("/changes/").status_code, 403)

    def test_editor_previews_removes_and_restores_over_http(self):
        self.client.force_login(self.editor)
        self.assertContains(self.client.get(f"/node/{self.up}/remove/preview/", **self.HX), self.down)
        self.assertContains(self.client.get(f"/node/{self.up}/replace/preview/?new_id={self.other}", **self.HX),
                            self.other)
        with self.commit():
            self.client.post(f"/node/{self.up}/remove/", **self.HX)
        self.assertFalse(Node.objects.filter(pk=self.up).exists())
        gk = ChangeLog.objects.get(entity="node", entity_id=self.up, action="delete").group_key
        self.assertEqual(self.client.get("/changes/").status_code, 200)
        with self.commit():
            self.client.post(f"/changes/{gk}/restore/", **self.HX)
        self.assertTrue(Edge.objects.filter(parent_id=self.up, child_id=self.down).exists())

    def test_api_answers_and_flags_truncation(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get("/api/graph/roots/").json()["ids"], sorted([self.up, self.other]))
        node = self.client.get(f"/api/graph/node/{self.down}/").json()
        self.assertEqual((node["parents"], node["category"]), ([self.up], self.leaf))
        self.assertRegex(node["created_at"], r"^\d{4}-\d\d-\d\dT")
        self.assertEqual(self.client.get(f"/api/graph/ancestors/{self.down}/").json()["ids"], [self.up])
        self.assertEqual(self.client.get(f"/api/graph/descendants/{self.up}/").json()["ids"], [self.down])
        common = self.client.get(f"/api/graph/common-upstream/?a={self.down}&b={self.other}").json()
        self.assertEqual(common["ids"], [])
        found = self.client.get("/api/graph/search/?q=&limit=2").json()
        self.assertEqual((len(found["results"]), found["total"], found["truncated"]), (2, 3, True))
        self.assertEqual(self.client.get("/api/graph/node/nope/").status_code, 404)

    def test_session_slides_and_ends_with_the_browser(self):
        self.client.force_login(self.viewer)
        r = self.client.get("/")
        cookie = r.cookies[settings.SESSION_COOKIE_NAME]
        self.assertEqual((cookie["expires"], cookie["max-age"]), ("", ""))
