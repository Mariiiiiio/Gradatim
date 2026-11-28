"""Core graph answers must equal the networkx oracle exactly, for this project's own domain."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.test import TestCase

from core.graph import get_graph
from core.registry import get_domain
from core.services import bulk_load

SYNTH = Path(settings.BASE_DIR) / "tools" / "synth.py"


def run_synth(out: Path, *args: str) -> dict:
    subprocess.run([sys.executable, str(SYNTH), str(settings.GRADATIM_DOMAIN), str(out), *args],
                   check=True, capture_output=True)
    return json.loads((out / "expected.json").read_text(encoding="utf-8"))


class CoreOracleTest(TestCase):
    SYNTH_ARGS = ("--seed", "11", "--zones", "3", "--rows", "60")

    @classmethod
    def setUpTestData(cls):
        tmp = Path(tempfile.mkdtemp(prefix="gradatim-oracle-"))
        cls.addClassCleanup(shutil.rmtree, tmp, True)
        cls.expected = exp = run_synth(tmp, *cls.SYNTH_ARGS)
        dom = get_domain()
        cls.id_of = {f"{c}|{code}|{z}": dom.compose_id(code, z, c) for c, code, z, _ in exp["nodes"]}
        cls.key_of = {v: k for k, v in cls.id_of.items()}
        with cls.captureOnCommitCallbacks(execute=True):
            cls.load_dataset(tmp, exp)

    @classmethod
    def load_dataset(cls, tmp: Path, exp: dict) -> None:
        """How the oracle graph gets into the database. Other modules override this with their own path."""
        nodes = [{"category": c, "code": code, "zone": z, "attrs": attrs} for c, code, z, attrs in exp["nodes"]]
        edges = [(cls.id_of["|".join(a)], cls.id_of["|".join(b)]) for a, b in exp["edges"]]
        bulk_load(nodes, edges, actor="oracle", audit="summary")

    def keys(self, ids):
        return sorted(self.key_of[i] for i in ids)

    def test_ids_are_unique_per_triple(self):
        self.assertEqual(len(self.key_of), len(self.expected["nodes"]))

    def test_nodes_edges_and_attributes(self):
        g = get_graph()
        self.assertEqual(sorted(self.key_of[n] for n in g.nodes), sorted(self.id_of))
        actual_edges = sorted([self.key_of[p].split("|"), self.key_of[c].split("|")]
                              for c, ps in g.parents.items() for p in ps)
        self.assertEqual(actual_edges, self.expected["edges"])
        for c, code, z, attrs in self.expected["nodes"]:
            self.assertEqual(dict(g.nodes[self.id_of[f"{c}|{code}|{z}"]].attrs), attrs)

    def test_roots(self):
        self.assertEqual(self.keys(get_graph().roots()), sorted("|".join(r) for r in self.expected["roots"]))

    def test_ancestors_of_every_node(self):
        g = get_graph()
        actual = {k: self.keys(g.ancestors(self.id_of[k])) for k in self.expected["ancestors"]}
        self.assertEqual(actual, self.expected["ancestors"])

    def test_descendants_of_every_node(self):
        g = get_graph()
        actual = {k: self.keys(g.descendants(self.id_of[k])) for k in self.expected["descendants"]}
        self.assertEqual(actual, self.expected["descendants"])

    def test_common_upstream_of_every_pair(self):
        g = get_graph()
        self.assertGreater(len(self.expected["common_upstream"]), 0)
        for case in self.expected["common_upstream"]:
            with self.subTest(a=case["a"], b=case["b"]):
                actual = self.keys(g.common_upstream(self.id_of[case["a"]], self.id_of[case["b"]]))
                self.assertEqual(actual, case["common"])

    def test_upstream_path_count_of_every_leaf(self):
        g = get_graph()
        actual = {k: g.upstream_path_count(self.id_of[k]) for k in self.expected["upstream_path_count"]}
        self.assertEqual(actual, self.expected["upstream_path_count"])

    def test_upstream_paths_enumerate_exactly_the_counted_paths(self):
        g = get_graph()
        for k, count in self.expected["upstream_path_count"].items():
            res = g.upstream_paths(self.id_of[k], limit=count)
            self.assertEqual((res.total, len(res.paths), res.truncated), (count, count, False))
            self.assertEqual(len(set(res.paths)), count)
            for path in res.paths:
                self.assertEqual(path[-1], self.id_of[k])
                self.assertEqual(g.parents.get(path[0], ()), ())
                for parent, child in zip(path, path[1:]):
                    self.assertIn(parent, g.parents[child])
