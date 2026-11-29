"""Assistant answers equal the networkx oracle, codes resolve the way users expect, and caps are announced."""
import shutil
import tempfile
from pathlib import Path

from assistant import service
from assistant.service import Status
from core import services
from verify.test_oracle_core import run_synth
from verify.test_readonly_assistant import ReadOnlyCase, nid, spec


def ask(question):
    return service.ask(question, actor="oracle", channel="web")


class AssistantOracleTest(ReadOnlyCase):
    SYNTH_ARGS = ("--seed", "23", "--zones", "3", "--rows", "40")
    sample = False

    def setUp(self):
        super().setUp()
        tmp = Path(tempfile.mkdtemp(prefix="gradatim-assistant-oracle-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        self.expected = exp = run_synth(tmp, *self.SYNTH_ARGS)
        self.id_of = {f"{c}|{code}|{z}": nid(code, c, z) for c, code, z, _ in exp["nodes"]}
        self.key_of = {v: k for k, v in self.id_of.items()}
        nodes = [{"category": c, "code": code, "zone": z, "attrs": attrs} for c, code, z, attrs in exp["nodes"]]
        edges = [(self.id_of["|".join(a)], self.id_of["|".join(b)]) for a, b in exp["edges"]]
        services.bulk_load(nodes, edges, actor="oracle", audit="summary")

    def keys(self, ids):
        return sorted(self.key_of[i] for i in ids)

    def test_impact_equals_oracle_descendants(self):
        for key, wanted in self.expected["descendants"].items():
            node = self.id_of[key]
            for q in (f"impact of {node}", f"{node}的下游"):
                with self.subTest(q=q):
                    a = ask(q)
                    self.assertEqual((a.status, a.intent.value, a.truncated), (Status.OK, "impact", False))
                    self.assertEqual(self.keys(a.data["descendants"]), wanted)
                    self.assertEqual(a.total, len(wanted))

    def test_path_equals_oracle_ancestors_and_path_counts(self):
        counts = self.expected["upstream_path_count"]
        complete = 0
        for key, wanted in self.expected["ancestors"].items():
            node = self.id_of[key]
            with self.subTest(node=key):
                a = ask(f"upstream of {node}")
                self.assertEqual((a.status, a.intent.value), (Status.OK, "path"))
                self.assertEqual(a.data["upstream_count"], len(wanted))
                if key in counts:
                    self.assertEqual(a.total, counts[key])
                self.assertEqual(a.truncated, len(a.data["paths"]) < a.total)
                if not a.truncated:
                    complete += 1
                    on_paths = {n for p in a.data["paths"] for n in p} - {node}
                    self.assertEqual(self.keys(on_paths), wanted)
        self.assertGreater(complete, len(self.expected["ancestors"]) // 2)

    def test_relationship_equals_oracle_common_upstream(self):
        cases = self.expected["common_upstream"]
        self.assertGreater(len(cases), 0)
        for case in cases:
            a_id, b_id = self.id_of[case["a"]], self.id_of[case["b"]]
            for q in (f"what do {a_id} and {b_id} share?", f"{a_id}和{b_id}的共同上游"):
                with self.subTest(q=q):
                    a = ask(q)
                    self.assertEqual((a.status, a.intent.value), (Status.OK, "relationship"))
                    self.assertEqual(self.keys(a.data["common"]), case["common"])


class ResolverTest(ReadOnlyCase):
    def setUp(self):
        super().setUp()
        t = self.top
        services.bulk_load([spec(c, t) for c in ("ABC-1-X", "ABC-10", "XY-1", "XY-10", "QQ-10", "QQ-11")]
                           + [spec("DUP1", t, "T1"), spec("DUP1", t, "T2")], [], actor="tester")

    def test_prefix_does_not_pull_neighbours_that_only_share_characters(self):
        a = ask("show ABC-1")
        self.assertEqual((a.status, [r["node_id"] for r in a.data["results"]]), (Status.OK, [nid("ABC-1-X", self.top)]))

    def test_exact_code_beats_prefix(self):
        a = ask("show xy-1")
        self.assertEqual([r["node_id"] for r in a.data["results"]], [nid("XY-1", self.top)])

    def test_mid_word_prefix_is_the_fallback_and_is_ambiguous(self):
        a = ask("upstream of QQ-1")
        self.assertEqual(a.status, Status.AMBIGUOUS)
        self.assertEqual(a.data["candidates"], sorted([nid("QQ-10", self.top), nid("QQ-11", self.top)]))

    def test_same_code_in_two_zones_asks_which_and_a_zone_settles_it(self):
        a = ask("upstream of DUP1")
        self.assertEqual((a.status, a.total), (Status.AMBIGUOUS, 2))
        self.assertEqual(a.blocks[0]["type"], "candidates")
        a = ask("upstream of DUP1 in T2")
        self.assertEqual((a.status, a.data["node"]), (Status.OK, nid("DUP1", self.top, "T2")))
        a = ask(f"upstream of {nid('DUP1', self.top, 'T1')}")
        self.assertEqual((a.status, a.data["node"]), (Status.OK, nid("DUP1", self.top, "T1")))

    def test_unknown_code_is_reported_not_guessed(self):
        a = ask("impact of NOPE-404")
        self.assertEqual((a.status, a.data["query"]), (Status.NOT_FOUND, "NOPE-404"))
        self.assertIn("NOPE-404", a.speech)
        self.assertIn("NOPE-404", ask("NOPE-404的下游").speech)

    def test_missing_nodes_ask_for_input(self):
        self.assertEqual(ask("what is upstream?").status, Status.NEED_INPUT)
        self.assertEqual(ask(f"what do {self.up} and nothing share").status, Status.NEED_INPUT)
        self.assertEqual(ask(f"upstream of {self.up} and {self.down}").status, Status.NEED_INPUT)


class CapTest(ReadOnlyCase):
    def test_path_cap_is_flagged_with_the_total_and_folded(self):
        t, layers = self.top, 8
        names = [[f"L{i}-{j}" for j in range(2)] for i in range(layers)]
        nodes = [spec(n, t) for layer in names for n in layer] + [spec("SINK", t)]
        edges = [(nid(p, t), nid(c, t)) for up, down in zip(names, names[1:]) for p in up for c in down]
        edges += [(nid(p, t), nid("SINK", t)) for p in names[-1]]
        services.bulk_load(nodes, edges, actor="tester")
        a = ask(f"upstream of {nid('SINK', t)}")
        self.assertEqual((a.status, a.truncated, a.total), (Status.OK, True, 2 ** layers))
        self.assertLess(len(a.data["paths"]), a.total)
        self.assertIn(str(2 ** layers), a.speech)
        tree = a.blocks[0]["tree"]
        self.assertEqual([level["id"] for level in tree], [nid("SINK", t)], "paths fold into one tree at the node")

    def test_impact_cap_is_flagged_with_the_total(self):
        t = self.top
        kids = [f"K{i:04d}" for i in range(service.LIST_LIMIT + 1)]
        services.bulk_load([spec("HUBX", t)] + [spec(k, t) for k in kids],
                           [(nid("HUBX", t), nid(k, t)) for k in kids], actor="tester", audit="summary")
        a = ask(f"impact of {nid('HUBX', t)}")
        self.assertEqual((a.truncated, a.total), (True, len(kids)))
        self.assertLess(len(a.data["descendants"]), a.total)
        self.assertEqual(sum(a.data["by_category"].values()), len(kids))
