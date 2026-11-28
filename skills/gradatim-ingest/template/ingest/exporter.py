"""Rebuild the domain spreadsheet from the in-memory graph snapshot: one row per root-to-sink path."""
from __future__ import annotations

import json
import os
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core.graph import Graph
from ingest.cleaner import Issue

DEFAULT_MAX_ROWS = int(os.environ.get("GRADATIM_EXPORT_MAX_ROWS", "200000"))
SAMPLE_ISSUES = 20


@dataclass
class ExportReport:
    rows: int = 0
    paths_total: int = 0
    truncated: bool = False
    unrepresentable_paths: int = 0
    unexported_attrs: int = 0
    inactive_nodes: int = 0
    issues: list[Issue] = field(default_factory=list)

    @property
    def lossless(self) -> bool:
        """Re-importing the file rebuilds this graph exactly (node status aside, which a sheet has no column for)."""
        return not (self.truncated or self.unrepresentable_paths or self.unexported_attrs)

    def counts(self) -> dict:
        return {"rows": self.rows, "paths_total": self.paths_total, "truncated": self.truncated,
                "unrepresentable_paths": self.unrepresentable_paths, "unexported_attrs": self.unexported_attrs,
                "inactive_nodes": self.inactive_nodes, "lossless": self.lossless}


def count_paths(g: Graph) -> int:
    """Root-to-sink paths, by one pass in reverse topological order."""
    indegree = {n: len(g.parents.get(n, ())) for n in g.nodes}
    order, queue = [], deque(n for n, d in indegree.items() if d == 0)
    while queue:
        n = queue.popleft()
        order.append(n)
        for c in g.children.get(n, ()):
            indegree[c] -= 1
            if indegree[c] == 0:
                queue.append(c)
    below: dict[str, int] = {}
    for n in reversed(order):
        kids = g.children.get(n, ())
        below[n] = 1 if not kids else sum(below.get(c, 0) for c in kids)
    return sum(below[r] for r in g.roots() if r in below)


def _cell(value):
    return value if isinstance(value, (str, int, float, bool)) or value is None else json.dumps(value)


def sheet_rows(g: Graph, domain, max_rows: int = DEFAULT_MAX_ROWS,
               progress: Callable[[int, int], None] = lambda done, total: None) -> tuple[list[list], ExportReport]:
    rep = ExportReport(paths_total=count_paths(g),
                       inactive_nodes=sum(1 for n in g.nodes.values() if n.status != "active"))
    columns = defaultdict(list)
    for i, p in enumerate(domain.path):
        columns[p.category].append(i)
    width = len(domain.path)
    attr_owner = [(a, columns[a.category][0]) for a in domain.attributes]
    written: set[tuple[str, str]] = set()
    rows: list[list] = []

    def problem(code, message):
        if len(rep.issues) < SAMPLE_ISSUES:
            rep.issues.append(Issue(code, message, severity="warning"))

    def emit(path: tuple[str, ...]) -> None:
        nodes = [g.nodes[n] for n in path]
        zone = nodes[0].zone
        placed: list = [None] * width
        pos = -1
        for n in nodes:
            col = next((i for i in columns.get(n.category, ()) if i > pos), None)
            if n.zone != zone or col is None:
                rep.unrepresentable_paths += 1
                problem("unrepresentable_path", f"path {' -> '.join(path)} does not fit one sheet row "
                        "(mixed zones or columns out of order)")
                return
            placed[col], pos = n, col
        attrs = []
        for a, col in attr_owner:
            owner = placed[col]
            value = owner.attrs.get(a.key) if owner is not None else None
            if value is not None:
                written.add((owner.node_id, a.key))
            attrs.append(_cell(value))
        rows.append([zone, *[n.code if n is not None else None for n in placed], *attrs])

    seen_paths = 0
    for root in g.roots():
        stack = [(root,)]
        while stack:
            path = stack.pop()
            kids = [c for c in g.children.get(path[-1], ()) if c not in path]
            if kids:
                stack.extend(path + (c,) for c in reversed(kids))
                continue
            if seen_paths >= max_rows:
                rep.truncated = True
                break
            seen_paths += 1
            emit(path)
            if seen_paths % 1000 == 0:
                progress(seen_paths, rep.paths_total)
        if rep.truncated:
            break
    rep.truncated = rep.truncated or seen_paths < rep.paths_total
    for n in g.nodes.values():
        for key in n.attrs:
            if (n.node_id, key) not in written:
                rep.unexported_attrs += 1
                problem("unexported_attribute", f"{n.node_id} {key} has no column in this domain's sheet")
    if rep.truncated:
        problem("truncated", f"export stopped at {max_rows} of {rep.paths_total} rows")
    rep.rows = len(rows)
    progress(seen_paths, rep.paths_total)
    return rows, rep


def write_xlsx(path: Path, domain, rows: list[list]) -> None:
    """Write next to the target and rename into place, so a crash never leaves half a file under the real name."""
    from openpyxl import Workbook

    path = Path(path)
    tmp = path.with_name(f".{path.name}.part")
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(title=(domain.sheet_name or domain.name)[:31])
    ws.append(domain.headers)
    for row in rows:
        ws.append(row)
    wb.save(tmp)
    os.replace(tmp, path)


def export_graph(path: Path, g: Graph, domain, max_rows: int = DEFAULT_MAX_ROWS,
                 progress: Callable[[int, int], None] = lambda done, total: None) -> ExportReport:
    rows, rep = sheet_rows(g, domain, max_rows, progress)
    write_xlsx(path, domain, rows)
    return rep
