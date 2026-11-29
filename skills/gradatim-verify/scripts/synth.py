"""Synthetic dataset + networkx ground truth for a Gradatim domain.

Writes:
  <out>/dataset.xlsx   one row per root-to-leaf path, in the domain's sheet layout
  <out>/expected.json  the graph and query answers computed independently with networkx

Nodes in expected.json are [category, code, zone] triples, never app node IDs,
so the oracle shares no code with the app under test.

usage: python synth.py domain.yaml OUT_DIR [--seed N] [--zones N] [--rows N] [--messy]
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import networkx as nx
import yaml
from openpyxl import Workbook


def build(dom: dict, seed: int, zones: int, rows_per_zone: int):
    rng = random.Random(seed)
    sheet = dom["sheet"]
    path_cols = sheet["path"]
    attrs = sheet.get("attributes", [])
    pool_size = {p["category"]: 2 + i * 2 for i, p in enumerate(path_cols)}
    g = nx.DiGraph()
    rows = []
    for z in range(1, zones + 1):
        zone = f"Z{z}"
        pools = {p["category"]: [f"{p['category'][:3].upper()}{n:03d}" for n in range(1, pool_size[p["category"]] + 1)]
                 for p in path_cols}
        for _ in range(rows_per_zone):
            chosen = [p for i, p in enumerate(path_cols)
                      if i in (0, len(path_cols) - 1) or rng.random() > 0.25]
            row = {sheet["zone_column"]: zone}
            prev = None
            for p in chosen:
                code = rng.choice(pools[p["category"]])
                node = (p["category"], code, zone)
                g.add_node(node)
                row[p["column"]] = code
                if prev is not None:
                    g.add_edge(prev, node)
                prev = node
            for a in attrs:
                code = row.get(next(p["column"] for p in path_cols if p["category"] == a["category"]))
                if code:
                    val = f"{a['key']}-{code}-{zone}"
                    g.nodes[(a["category"], code, zone)].setdefault("attrs", {})[a["key"]] = val
                    row[a["column"]] = val
            rows.append(row)
    return g, rows


def write_xlsx(dom: dict, rows: list[dict], path: Path, messy: bool, rng: random.Random):
    sheet = dom["sheet"]
    headers = ([sheet["zone_column"]] + [p["column"] for p in sheet["path"]]
               + [a["column"] for a in sheet.get("attributes", [])] + list(sheet.get("ignore_columns", [])))
    wb = Workbook()
    ws = wb.active
    ws.title = sheet.get("sheet_name", "Sheet1")
    ws.append(headers)
    rows = sorted(rows, key=lambda r: r[sheet["zone_column"]])
    for r in rows:
        ws.append([r.get(h, "") or None for h in headers])
        if messy and rng.random() < 0.1:
            ws.append([None] * len(headers))
    if messy:
        zone_col = 1
        start = 2
        for i in range(3, ws.max_row + 2):
            cur = ws.cell(i, zone_col).value if i <= ws.max_row else object()
            if cur != ws.cell(start, zone_col).value or cur is None:
                if i - 1 > start and ws.cell(start, zone_col).value is not None:
                    ws.merge_cells(start_row=start, start_column=zone_col, end_row=i - 1, end_column=zone_col)
                start = i
        ws.append(["Total", len(rows)] + [None] * (len(headers) - 2))
    wb.save(path)


def answers(g: nx.DiGraph, rng: random.Random) -> dict:
    nodes = sorted(g.nodes)
    leaves = [n for n in nodes if g.out_degree(n) == 0]
    pairs = [tuple(rng.sample(leaves, 2)) for _ in range(min(25, len(leaves) // 2))]
    paths = {}
    for n in nx.topological_sort(g):
        preds = list(g.predecessors(n))
        paths[n] = 1 if not preds else sum(paths[p] for p in preds)
    return {
        "nodes": [[*n, g.nodes[n].get("attrs", {})] for n in nodes],
        "edges": sorted([[*a], [*b]] for a, b in g.edges),
        "roots": sorted([*n] for n in nodes if g.in_degree(n) == 0),
        "ancestors": {"|".join(n): sorted("|".join(a) for a in nx.ancestors(g, n)) for n in nodes},
        "descendants": {"|".join(n): sorted("|".join(d) for d in nx.descendants(g, n)) for n in nodes},
        "common_upstream": [{"a": "|".join(a), "b": "|".join(b),
                             "common": sorted("|".join(c) for c in nx.ancestors(g, a) & nx.ancestors(g, b))}
                            for a, b in pairs],
        "upstream_path_count": {"|".join(n): paths[n] for n in leaves},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("domain")
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--zones", type=int, default=2)
    ap.add_argument("--rows", type=int, default=40, help="rows per zone")
    ap.add_argument("--messy", action="store_true", help="merged zone cells, blank rows, a total row")
    a = ap.parse_args()
    dom = yaml.safe_load(open(a.domain, encoding="utf-8"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    g, rows = build(dom, a.seed, a.zones, a.rows)
    assert nx.is_directed_acyclic_graph(g)
    rng = random.Random(a.seed + 1)
    write_xlsx(dom, rows, out / "dataset.xlsx", a.messy, rng)
    (out / "expected.json").write_text(json.dumps(answers(g, rng), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{dom['name']}: {g.number_of_nodes()} nodes, {g.number_of_edges()} edges, {len(rows)} rows -> {out}")


if __name__ == "__main__":
    main()
