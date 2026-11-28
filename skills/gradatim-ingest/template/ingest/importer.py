"""Clean sheet rows -> nodes and edges -> core.services.bulk_load, chunked, one bad row at a time."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Iterable, Literal

from django.db import DatabaseError, transaction

from core import services
from core.graph import Graph
from core.models import Node
from ingest.cleaner import Issue, SheetRow

CHUNK_ROWS = 250
Mode = Literal["append", "replace_zone"]
REJECTION_CODE = {services.CycleError: "cycle", services.HierarchyError: "hierarchy",
                  services.Conflict: "category_conflict"}


class Cancelled(Exception):
    """Raised between chunks or rows when the cancel check says stop; carries the report so far."""


@dataclass(frozen=True)
class Options:
    mode: Mode = "append"
    zone: str | None = None
    dry_run: bool = False
    audit: services.AuditMode = "summary"

    def __post_init__(self):
        if self.mode not in ("append", "replace_zone"):
            raise ValueError(f"mode must be append or replace_zone, got {self.mode!r}")
        if self.mode == "replace_zone" and not self.zone:
            raise ValueError("replace_zone needs a zone")
        if self.audit not in services.AUDIT_MODES:
            raise ValueError(f"audit must be one of {list(services.AUDIT_MODES)}")


@dataclass
class NodeSpec:
    code: str
    zone: str
    category: str
    attrs: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RowPlan:
    number: int
    node_ids: tuple[str, ...]

    @property
    def edges(self) -> list[tuple[str, str]]:
        return list(zip(self.node_ids, self.node_ids[1:]))


@dataclass
class Plan:
    nodes: dict[str, NodeSpec] = field(default_factory=dict)
    rows: list[RowPlan] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    rejected: int = 0
    skipped_other_zones: int = 0


def _limits():
    f = Node._meta.get_field
    return f("code").max_length, f("zone").max_length, f("node_id").max_length


def plan_rows(rows: Iterable[SheetRow], domain, zone: str | None = None) -> Plan:
    """Pure: decide every node, edge and attribute the rows describe, and every row that cannot be used."""
    plan = Plan()
    code_max, zone_max, id_max = _limits()
    attr_column_owner = {}
    for a in domain.attributes:
        attr_column_owner[a.column] = next(i for i, p in enumerate(domain.path) if p.category == a.category)
    for row in rows:
        v = row.values
        row_zone = v.get(domain.zone_column)
        if zone is not None and row_zone != zone:
            plan.skipped_other_zones += 1
            continue

        def reject(code, message, column=None):
            plan.rejected += 1
            plan.issues.append(Issue(code, message, row=row.number, column=column))

        if row_zone is None:
            reject("missing_zone", f"no {domain.zone_column}", domain.zone_column)
            continue
        if len(row_zone) > zone_max:
            reject("too_long", f"zone is longer than {zone_max} characters", domain.zone_column)
            continue
        chain: list[tuple[int, str, str]] = []
        for i, p in enumerate(domain.path):
            code = v.get(p.column)
            if code is not None:
                chain.append((i, code, domain.compose_id(code, row_zone, p.category)))
        if not chain:
            reject("empty_path", "no path column has a value")
            continue
        bad = next(((i, code) for i, code, nid in chain if len(code) > code_max or len(nid) > id_max), None)
        if bad:
            reject("too_long", f"{bad[1][:40]!r}... is too long for a node code or ID", domain.path[bad[0]].column)
            continue
        ids = [nid for _, _, nid in chain]
        if len(set(ids)) != len(ids):
            reject("repeated_node", f"the row names the same node twice: {ids}")
            continue
        clash = next(((i, nid) for i, _, nid in chain
                      if nid in plan.nodes and plan.nodes[nid].category != domain.path[i].category), None)
        if clash:
            i, nid = clash
            reject("category_conflict", f"{nid} is already a {plan.nodes[nid].category}, "
                   f"not a {domain.path[i].category}", domain.path[i].column)
            continue
        for i, code, nid in chain:
            plan.nodes.setdefault(nid, NodeSpec(code, row_zone, domain.path[i].category))
        by_column = {i: nid for i, _, nid in chain}
        for a in domain.attributes:
            value = v.get(a.column)
            owner = by_column.get(attr_column_owner[a.column])
            if value is None or owner is None:
                continue
            attrs = plan.nodes[owner].attrs
            if a.key in attrs and attrs[a.key] != value:
                plan.issues.append(Issue("attribute_conflict", f"{owner} {a.key}: {attrs[a.key]!r} replaced by "
                                         f"{value!r}", row=row.number, column=a.column, severity="warning"))
            attrs[a.key] = value
        plan.rows.append(RowPlan(row.number, tuple(ids)))
    return plan


@dataclass
class Report:
    rows_total: int = 0
    rows_imported: int = 0
    rows_rejected: int = 0
    created_nodes: int = 0
    updated_nodes: int = 0
    created_edges: int = 0
    removed_nodes: int = 0
    removed_edges: int = 0
    group_key: str = ""
    dry_run: bool = False
    issues: list[Issue] = field(default_factory=list)

    def counts(self) -> dict:
        return {k: getattr(self, k) for k in ("rows_total", "rows_imported", "rows_rejected", "created_nodes",
                                              "updated_nodes", "created_edges", "removed_nodes", "removed_edges")}


class _Rollback(Exception):
    pass


def load(plan: Plan, options: Options, base: Graph, actor: str,
         progress: Callable[[int, int], None] = lambda done, total: None,
         cancelled: Callable[[], bool] = lambda: False) -> Report:
    """Write a plan through core.services.

    Append mode commits one transaction per chunk, so a crash or cancel keeps finished chunks and a rerun
    converges (every write is an upsert). Replace-zone and dry runs are one transaction, all or nothing.
    A chunk that fails is retried row by row, each in its own savepoint, so a bad row becomes an issue.
    """
    rep = Report(rows_total=len(plan.rows) + plan.rejected, rows_rejected=plan.rejected,
                 issues=list(plan.issues), dry_run=options.dry_run, group_key=services.new_group_key())
    replaced = options.zone if options.mode == "replace_zone" else None

    def spec(nid: str) -> dict:
        s = plan.nodes[nid]
        cur = base.nodes.get(nid) if s.zone != replaced else None
        attrs = {**(dict(cur.attrs) if cur else {}), **s.attrs}
        status = cur.status if cur else Node.Status.ACTIVE
        return {"code": s.code, "zone": s.zone, "category": s.category, "attrs": attrs, "status": status}

    def write(rows: list[RowPlan]):
        nids = dict.fromkeys(n for r in rows for n in r.node_ids)
        edges = [e for r in rows for e in r.edges]
        res = services.bulk_load([spec(n) for n in nids], edges, actor=actor, audit=options.audit,
                                 group_key=rep.group_key)
        rep.created_nodes += res.created_nodes
        rep.updated_nodes += res.updated_nodes
        rep.created_edges += res.created_edges
        rep.rows_imported += len(rows)

    def chunk(rows: list[RowPlan]):
        try:
            with transaction.atomic():
                write(rows)
            return
        except (services.ServiceError, DatabaseError):
            pass
        for r in rows:
            if cancelled():
                raise Cancelled(rep)
            try:
                with transaction.atomic():
                    write([r])
            except (services.ServiceError, DatabaseError) as e:
                rep.rows_rejected += 1
                rep.issues.append(Issue(REJECTION_CODE.get(type(e), "rejected"), str(e), row=r.number))

    def run():
        if replaced:
            gone = services.remove_zone(replaced, actor=actor, audit=options.audit, group_key=rep.group_key)
            rep.removed_nodes, rep.removed_edges = gone.removed_nodes, gone.removed_edges
        for start in range(0, len(plan.rows), CHUNK_ROWS):
            if cancelled():
                raise Cancelled(rep)
            chunk(plan.rows[start:start + CHUNK_ROWS])
            progress(min(start + CHUNK_ROWS, len(plan.rows)), len(plan.rows))

    if not (options.dry_run or replaced):
        run()
        return rep
    try:
        with transaction.atomic():
            run()
            if options.dry_run:
                raise _Rollback()
    except _Rollback:
        pass
    return rep
