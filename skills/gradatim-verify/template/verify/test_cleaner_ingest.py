"""Spreadsheet cleaning and row planning, on workbooks built in memory for this project's domain."""
from unittest import mock

from django.test import SimpleTestCase, TestCase
from openpyxl import Workbook

from core import services
from core.graph import get_graph
from core.models import Edge, Node
from core.registry import get_domain
from ingest import importer
from ingest.cleaner import SheetRow, clean_cell, clean_workbook

ZONE = "T1"


def workbook(headers, rows, title=None, extra_first_sheet=False):
    dom = get_domain()
    wb = Workbook()
    ws = wb.active
    if extra_first_sheet:
        ws.title = "Readme"
        ws.append(["notes only"])
        ws = wb.create_sheet()
    ws.title = title or dom.sheet_name or "Data"
    ws.append(headers)
    for r in rows:
        ws.append(r)
    return wb


def domain_row(**by_column):
    return [by_column.get(h) for h in get_domain().headers]


def issue_codes(issues):
    return sorted({i.code for i in issues})



def respell(header: str) -> str:
    """A spelling the cleaner must still recognise: other letter case, or doubled inner spacing.

    Scripts without letter case (Chinese, Japanese, Korean) and single-word headers have no such spelling.
    """
    swapped = header.swapcase()
    if swapped != header:
        return swapped
    return header.replace(" ", "  ") if " " in header.strip() else header

class CellTest(SimpleTestCase):
    def test_empty_spellings_and_excel_numbers(self):
        for raw in (None, "", "   ", "nan", "NaN", "None", "　"):
            self.assertIsNone(clean_cell(raw), raw)
        self.assertEqual(clean_cell(50.0), "50")
        self.assertEqual(clean_cell(7), "7")
        self.assertEqual(clean_cell(1.5), "1.5")
        self.assertEqual(clean_cell("  A-1 "), "A-1")


class CleanWorkbookTest(SimpleTestCase):
    def setUp(self):
        self.dom = get_domain()
        self.first, self.last = self.dom.path[0].column, self.dom.path[-1].column

    def test_merged_cells_blank_rows_and_total_rows(self):
        dom = self.dom
        rows = [domain_row(**{dom.zone_column: ZONE, self.first: "R1", self.last: f"L{i}"}) for i in range(3)]
        rows.insert(1, [None] * len(dom.headers))
        rows.append(["Total", 3] + [None] * (len(dom.headers) - 2))
        rows.append(["小計", None, 3] + [None] * (len(dom.headers) - 3))
        wb = workbook(dom.headers, rows)
        ws = wb[wb.sheetnames[-1]]
        zone_col = dom.headers.index(dom.zone_column) + 1
        ws.merge_cells(start_row=2, start_column=zone_col, end_row=5, end_column=zone_col)
        res = clean_workbook(wb, dom)
        self.assertTrue(res.ok, res.issues)
        self.assertEqual((res.blank_rows, res.summary_rows), (0, 2))
        self.assertEqual([r.values.get(dom.zone_column) for r in res.rows], [ZONE] * 4,
                         "the merged range fills every row it covers, the blank row included")
        self.assertEqual([r.number for r in res.rows], [2, 3, 4, 5])

    def test_blank_rows_are_dropped_and_counted(self):
        dom = self.dom
        rows = [domain_row(**{dom.zone_column: ZONE, self.first: "R1", self.last: "L1"}),
                [None] * len(dom.headers), ["  ", "nan"] + [None] * (len(dom.headers) - 2),
                domain_row(**{dom.zone_column: ZONE, self.first: "R2", self.last: "L2"})]
        res = clean_workbook(workbook(dom.headers, rows), dom)
        self.assertEqual((len(res.rows), res.blank_rows, res.summary_rows), (2, 2, 0))

    def test_a_full_row_that_starts_with_total_is_data_not_a_summary(self):
        dom = self.dom
        full = {h: "Total" if h == dom.zone_column else f"V{i}" for i, h in enumerate(dom.headers)}
        res = clean_workbook(workbook(dom.headers, [[full[h] for h in dom.headers]]), dom)
        self.assertEqual((len(res.rows), res.summary_rows), (1, 0))

    def test_int_valued_codes_lose_the_float_tail(self):
        dom = self.dom
        res = clean_workbook(workbook(dom.headers, [domain_row(**{dom.zone_column: ZONE, self.first: 50.0,
                                                                   self.last: 7})]), dom)
        self.assertEqual((res.rows[0].values[self.first], res.rows[0].values[self.last]), ("50", "7"))

    def test_unknown_missing_and_respelled_headers_are_reported_by_name(self):
        dom = self.dom
        dropped = dom.path[1].column
        respelled = {h: respell(h) for h in dom.headers if h != dropped and respell(h) != h}
        headers = [respelled.get(h, h) for h in dom.headers if h != dropped] + ["Mystery"]
        res = clean_workbook(workbook(headers, [[ZONE] + ["X"] * (len(headers) - 1)]), dom)
        self.assertTrue(res.ok)
        by_code = {(i.code, i.column) for i in res.issues}
        self.assertIn(("unknown_column", "Mystery"), by_code)
        self.assertIn(("missing_column", dropped), by_code)
        for canon in respelled:
            self.assertIn(("renamed_column", canon), by_code)
        self.assertNotIn("Mystery", res.rows[0].values)

    def test_missing_zone_column_is_fatal(self):
        dom = self.dom
        headers = [h for h in dom.headers if h != dom.zone_column]
        res = clean_workbook(workbook(headers, [["X"] * len(headers)]), dom)
        self.assertFalse(res.ok)
        self.assertIn("missing_zone_column", issue_codes(res.issues))

    def test_ignored_columns_are_accepted_silently(self):
        dom = self.dom
        if not dom.ignore_columns:
            self.skipTest("this domain ignores no columns")
        headers = dom.headers + list(dom.ignore_columns)
        res = clean_workbook(workbook(headers, [[ZONE] + ["X"] * (len(headers) - 1)]), dom)
        self.assertEqual(issue_codes(res.issues), [])
        self.assertFalse(set(dom.ignore_columns) & set(res.rows[0].values))

    def test_sheet_choice(self):
        dom = self.dom
        rows = [domain_row(**{dom.zone_column: ZONE, self.first: "R1", self.last: "L1"})]
        if dom.sheet_name:
            res = clean_workbook(workbook(dom.headers, rows, extra_first_sheet=True), dom)
            self.assertEqual((res.sheet, len(res.rows)), (dom.sheet_name, 1))
            res = clean_workbook(workbook(dom.headers, rows, title="Other"), dom)
            self.assertEqual(issue_codes(res.issues), ["missing_sheet"])
        else:
            res = clean_workbook(workbook(dom.headers, rows, title="Anything"), dom)
            self.assertEqual((res.sheet, len(res.rows)), ("Anything", 1))


def same_level_columns(dom):
    for i, a in enumerate(dom.path):
        for b in dom.path[i + 1:]:
            if dom.level(a.category) == dom.level(b.category):
                return a, b
    return None


def collides_across_categories(dom):
    cats = [p.category for p in dom.path]
    return dom.compose_id("X", ZONE, cats[0]) == dom.compose_id("X", ZONE, cats[1])


class PlanTest(SimpleTestCase):
    def setUp(self):
        self.dom = get_domain()
        self.first, self.last = self.dom.path[0], self.dom.path[-1]

    def row(self, n, **cols):
        return SheetRow(n, {k: v for k, v in cols.items() if v is not None})

    def test_chain_follows_the_filled_path_columns_in_order(self):
        dom = self.dom
        mid = dom.path[1]
        plan = importer.plan_rows([self.row(2, **{dom.zone_column: ZONE, self.first.column: "A",
                                                  mid.column: "B", self.last.column: "C"}),
                                   self.row(3, **{dom.zone_column: ZONE, self.first.column: "A",
                                                  self.last.column: "D"})], dom)
        ids = lambda code, p: dom.compose_id(code, ZONE, p.category)
        self.assertEqual(plan.rows[0].edges, [(ids("A", self.first), ids("B", mid)), (ids("B", mid), ids("C", self.last))])
        self.assertEqual(plan.rows[1].edges, [(ids("A", self.first), ids("D", self.last))])
        self.assertEqual(len(plan.nodes), 4)

    def test_unusable_rows_become_issues_with_their_row_number(self):
        dom = self.dom
        plan = importer.plan_rows([
            self.row(2, **{self.first.column: "A"}),
            self.row(3, **{dom.zone_column: ZONE}),
            self.row(4, **{dom.zone_column: ZONE, self.first.column: "A" * 300}),
            self.row(5, **{dom.zone_column: ZONE, self.first.column: "A", self.last.column: "B"}),
        ], dom)
        self.assertEqual([(i.row, i.code) for i in plan.issues],
                         [(2, "missing_zone"), (3, "empty_path"), (4, "too_long")])
        self.assertEqual((len(plan.rows), plan.rejected), (1, 3))

    def test_attribute_conflicts_are_reported_and_the_last_value_wins(self):
        dom = self.dom
        a = dom.attributes[0]
        owner = next(p for p in dom.path if p.category == a.category)
        other = self.first if owner != self.first else self.last
        base = {dom.zone_column: ZONE, owner.column: "N1", other.column: "M1"}
        plan = importer.plan_rows([self.row(2, **base, **{a.column: "one"}),
                                   self.row(3, **base, **{a.column: "one"}),
                                   self.row(4, **base, **{a.column: "two"})], dom)
        self.assertEqual([(i.row, i.code, i.severity) for i in plan.issues], [(4, "attribute_conflict", "warning")])
        self.assertEqual(plan.nodes[dom.compose_id("N1", ZONE, owner.category)].attrs, {a.key: "two"})
        self.assertEqual(len(plan.rows), 3)

    def test_one_id_for_two_categories_rejects_the_later_row(self):
        dom = self.dom
        if not collides_across_categories(dom):
            self.skipTest("this domain's ID template includes the category")
        a, b = dom.path[0], dom.path[1]
        plan = importer.plan_rows([self.row(2, **{dom.zone_column: ZONE, a.column: "X", b.column: "Y"}),
                                   self.row(3, **{dom.zone_column: ZONE, a.column: "Z", b.column: "X"})], dom)
        self.assertEqual([(i.row, i.code) for i in plan.issues], [(3, "category_conflict")])

    def test_zone_filter_skips_other_zones(self):
        dom = self.dom
        rows = [self.row(n, **{dom.zone_column: z, self.first.column: "A", self.last.column: "B"})
                for n, z in ((2, ZONE), (3, "OTHER"))]
        plan = importer.plan_rows(rows, dom, zone=ZONE)
        self.assertEqual((len(plan.rows), plan.skipped_other_zones), (1, 1))


class LoadTest(TestCase):
    def setUp(self):
        self.dom = get_domain()
        self.first, self.last = self.dom.path[0], self.dom.path[-1]

    def rows(self, n, zone=ZONE, prefix="R"):
        dom = self.dom
        return [SheetRow(i + 2, {dom.zone_column: zone, self.first.column: f"{prefix}{i // 3}",
                                 self.last.column: f"L{prefix}{i}"}) for i in range(n)]

    def load(self, rows, options=importer.Options(), **kw):
        plan = importer.plan_rows(rows, self.dom, options.zone)
        with self.captureOnCommitCallbacks(execute=True):
            return importer.load(plan, options, get_graph(), actor="tester", **kw)

    def test_a_row_the_services_refuse_becomes_an_issue_and_the_rest_import(self):
        dom = self.dom
        pair = same_level_columns(dom)
        if pair:
            a, b = pair
            services.bulk_load([{"code": "Q", "zone": ZONE, "category": b.category},
                                {"code": "P", "zone": ZONE, "category": a.category}],
                               [(dom.compose_id("Q", ZONE, b.category), dom.compose_id("P", ZONE, a.category))],
                               actor="tester")
            bad = SheetRow(90, {dom.zone_column: ZONE, a.column: "P", b.column: "Q"})
            code = "cycle"
        elif collides_across_categories(dom):
            services.create_node("P", ZONE, self.first.category, actor="tester")
            bad = SheetRow(90, {dom.zone_column: ZONE, self.last.column: "P", dom.path[-2].column: "Z"})
            code = "category_conflict"
        else:
            self.skipTest("this domain's sheet cannot describe a row the services refuse")
        rows = self.rows(5) + [bad] + self.rows(5, prefix="S")
        rep = self.load(rows)
        self.assertEqual([(i.row, i.code) for i in rep.issues], [(90, code)])
        self.assertEqual((rep.rows_imported, rep.rows_rejected), (10, 1))

    def test_dry_run_writes_nothing_but_reports_the_counts(self):
        rep = self.load(self.rows(6), importer.Options(dry_run=True))
        self.assertEqual((rep.rows_imported, rep.created_edges), (6, 6))
        self.assertEqual((Node.objects.count(), Edge.objects.count()), (0, 0))

    def test_append_keeps_attrs_and_status_the_sheet_does_not_mention(self):
        self.load(self.rows(3))
        nid = self.dom.compose_id("R0", ZONE, self.first.category)
        with self.captureOnCommitCallbacks(execute=True):
            services.update_node(nid, {"note": "kept"}, actor="tester")
            services.set_status(nid, "inactive", actor="tester")
        self.load(self.rows(3))
        n = Node.objects.get(pk=nid)
        self.assertEqual((n.attrs, n.status), ({"note": "kept"}, "inactive"))

    def test_replace_zone_swaps_only_that_zone(self):
        self.load(self.rows(6) + self.rows(3, zone="KEEP"))
        rep = self.load(self.rows(2, prefix="N"), importer.Options(mode="replace_zone", zone=ZONE))
        self.assertGreater(rep.removed_nodes, 0)
        zones = sorted(set(Node.objects.values_list("zone", "code")))
        self.assertEqual([c for z, c in zones if z == ZONE], ["LN0", "LN1", "N0"])
        self.assertEqual(len([1 for z, _ in zones if z == "KEEP"]), 4)

    def test_cancel_between_chunks(self):
        calls = []

        def cancelled():
            calls.append(1)
            return len(calls) > 1

        with mock.patch.object(importer, "CHUNK_ROWS", 4):
            with self.assertRaises(importer.Cancelled) as stop:
                self.load(self.rows(12), cancelled=cancelled)
            self.assertEqual(stop.exception.args[0].rows_imported, 4)
            self.assertEqual(Edge.objects.count(), 4, "append mode keeps the finished chunk")
            calls.clear()
            with self.assertRaises(importer.Cancelled):
                self.load(self.rows(12, zone="T2"), importer.Options(mode="replace_zone", zone="T2"),
                          cancelled=cancelled)
            self.assertFalse(Node.objects.filter(zone="T2").exists(), "replace_zone is all or nothing")

    def test_progress_reports_every_chunk(self):
        seen = []
        with mock.patch.object(importer, "CHUNK_ROWS", 4):
            self.load(self.rows(10), progress=lambda d, t: seen.append((d, t)))
        self.assertEqual(seen, [(4, 10), (8, 10), (10, 10)])
