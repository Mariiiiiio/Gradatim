from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field

from django.db import connection

from core.models import Edge, Node
from core.registry import get_domain


def would_create_cycle(parent_id: str, child_id: str) -> bool:
    """True when the child already reaches the parent, so parent -> child would close a loop.

    One recursive CTE over the parent's ancestors; never a whole-graph closure.
    """
    if parent_id == child_id:
        return True
    q = connection.ops.quote_name
    table, p_col, c_col = (q(Edge._meta.db_table), q(Edge._meta.get_field("parent").column),
                           q(Edge._meta.get_field("child").column))
    sql = (
        f"WITH RECURSIVE up (nid) AS ("
        f" SELECT {p_col} FROM {table} WHERE {c_col} = %s"
        f" UNION SELECT e.{p_col} FROM {table} e JOIN up ON e.{c_col} = up.nid"
        f") SELECT 1 FROM up WHERE nid = %s LIMIT 1"
    )
    with connection.cursor() as cur:
        cur.execute(sql, [parent_id, child_id])
        return cur.fetchone() is not None


def kahn_leftover(node_ids, edges) -> list[str]:
    """Nodes that Kahn topological peeling cannot remove, i.e. nodes on or behind a cycle."""
    indegree = Counter()
    children = defaultdict(list)
    nodes = set(node_ids)
    for p, c in edges:
        nodes.update((p, c))
        indegree[c] += 1
        children[p].append(c)
    queue = deque(n for n in nodes if indegree[n] == 0)
    removed = 0
    while queue:
        n = queue.popleft()
        removed += 1
        for c in children[n]:
            indegree[c] -= 1
            if indegree[c] == 0:
                queue.append(c)
    return sorted(n for n in nodes if indegree[n] > 0) if removed < len(nodes) else []


def find_cycles() -> list[str]:
    return kahn_leftover(Node.objects.values_list("node_id", flat=True),
                         Edge.objects.values_list("parent_id", "child_id"))


def orphans() -> list[str]:
    return sorted(Node.objects.filter(parent_edges__isnull=True, child_edges__isnull=True)
                  .values_list("node_id", flat=True))


def roots_per_zone() -> dict[str, int]:
    rows = Node.objects.filter(parent_edges__isnull=True).values_list("zone", flat=True)
    return dict(sorted(Counter(rows).items()))


def unknown_categories() -> list[str]:
    known = set(get_domain().by_key)
    return sorted(Node.objects.exclude(category__in=known).values_list("node_id", flat=True))


def hierarchy_violations() -> list[tuple[str, str]]:
    dom = get_domain()
    cats = dict(Node.objects.filter(category__in=list(dom.by_key)).values_list("node_id", "category"))
    return sorted((p, c) for p, c in Edge.objects.values_list("parent_id", "child_id")
                  if p in cats and c in cats and not dom.can_feed(cats[p], cats[c]))


@dataclass(frozen=True)
class IntegrityReport:
    cycles: list = field(default_factory=list)
    orphans: list = field(default_factory=list)
    hierarchy_violations: list = field(default_factory=list)
    unknown_categories: list = field(default_factory=list)
    roots_per_zone: dict = field(default_factory=dict)

    PROBLEMS = ("cycles", "orphans", "hierarchy_violations", "unknown_categories")

    @property
    def problem_count(self) -> int:
        return sum(len(getattr(self, k)) for k in self.PROBLEMS)

    @property
    def ok(self) -> bool:
        return self.problem_count == 0


def run_all() -> IntegrityReport:
    return IntegrityReport(
        cycles=find_cycles(),
        orphans=orphans(),
        hierarchy_violations=hierarchy_violations(),
        unknown_categories=unknown_categories(),
        roots_per_zone=roots_per_zone(),
    )
