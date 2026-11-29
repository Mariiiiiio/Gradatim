"""The networkx oracle again, but the graph arrives through the real spreadsheet pipeline; then a round trip."""
from pathlib import Path

from core.graph import bump_version, get_graph
from core.models import Edge, Node
from core.registry import get_domain
from ingest import exporter, importer
from ingest.cleaner import clean_file
from verify import test_oracle_core as core_oracle


def import_path(path: Path, options: importer.Options = importer.Options(), actor: str = "oracle"):
    clean = clean_file(path, get_domain())
    assert clean.ok, [i for i in clean.issues if i.severity == "error"]
    plan = importer.plan_rows(clean.rows, get_domain(), options.zone)
    return clean, importer.load(plan, options, get_graph(), actor=actor)


def graph_state(g):
    nodes = sorted((n.node_id, n.code, n.category, n.zone, tuple(sorted(n.attrs.items()))) for n in g.nodes.values())
    edges = sorted((p, c) for c, ps in g.parents.items() for p in ps)
    return nodes, edges


class SpreadsheetOracleTest(core_oracle.CoreOracleTest):
    SYNTH_ARGS = ("--seed", "11", "--zones", "3", "--rows", "120", "--messy")

    @classmethod
    def load_dataset(cls, tmp, exp):
        cls.tmp = tmp
        cls.clean, cls.report = import_path(tmp / "dataset.xlsx")

    def test_the_messy_sheet_is_cleaned_and_every_row_imports(self):
        self.assertEqual(self.clean.summary_rows, 1)
        self.assertGreater(self.clean.blank_rows, 0)
        self.assertEqual(self.report.rows_rejected, 0, self.report.issues)
        self.assertGreater(self.report.rows_total, importer.CHUNK_ROWS, "the sheet spans more than one chunk")
        self.assertEqual(self.report.created_nodes, len(self.expected["nodes"]))
        self.assertEqual(self.report.created_edges, len(self.expected["edges"]))

    def test_export_then_reimport_into_an_empty_database_gives_the_same_graph(self):
        before = graph_state(get_graph())
        out = self.tmp / "export.xlsx"
        rep = exporter.export_graph(out, get_graph(), get_domain())
        self.assertTrue(rep.lossless, rep.issues)
        self.assertEqual(rep.rows, sum(self.expected["upstream_path_count"].values()))
        Edge.objects.all().delete()
        Node.objects.all().delete()
        bump_version()
        self.assertEqual(len(get_graph().nodes), 0)
        with self.captureOnCommitCallbacks(execute=True):
            clean, again = import_path(out)
        self.assertEqual((clean.blank_rows, clean.summary_rows, again.rows_rejected), (0, 0, 0))
        self.assertEqual(graph_state(get_graph()), before)

    def test_reimporting_the_same_sheet_changes_nothing(self):
        before = graph_state(get_graph())
        with self.captureOnCommitCallbacks(execute=True):
            _, again = import_path(self.tmp / "dataset.xlsx")
        self.assertEqual((again.created_nodes, again.updated_nodes, again.created_edges), (0, 0, 0))
        self.assertEqual(graph_state(get_graph()), before)
