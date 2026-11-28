"""Immutable in-process graph snapshot, synced across processes by a version number.

The shared cache holds only an integer version. Each process keeps its own
snapshot and rebuilds it when the cached version differs from the one it was
built at. Writers bump the version after commit (see `bump_version_on_commit`).
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Iterable, Mapping

from django.core.cache import cache as default_cache
from django.db import transaction

VERSION_KEY = "gradatim:graph_version"


@dataclass(frozen=True)
class NodeView:
    node_id: str
    code: str
    category: str
    zone: str
    status: str
    attrs: Mapping


@dataclass(frozen=True)
class Group:
    code: str
    category: str
    parents: tuple[str, ...]
    node_ids: tuple[str, ...]


@dataclass(frozen=True)
class PathResult:
    paths: tuple[tuple[str, ...], ...]
    total: int
    truncated: bool


@dataclass(frozen=True)
class Graph:
    version: int
    nodes: Mapping[str, NodeView]
    parents: Mapping[str, tuple[str, ...]]
    children: Mapping[str, tuple[str, ...]]
    _path_counts: dict = field(default_factory=dict, compare=False, repr=False)

    @classmethod
    def build(cls, version: int, nodes: Iterable[NodeView], edges: Iterable[tuple[str, str]]) -> Graph:
        node_map = {n.node_id: n for n in nodes}
        parents, children = defaultdict(list), defaultdict(list)
        for p, c in edges:
            parents[c].append(p)
            children[p].append(c)
        return cls(
            version=version,
            nodes=MappingProxyType(node_map),
            parents=MappingProxyType({k: tuple(sorted(v)) for k, v in parents.items()}),
            children=MappingProxyType({k: tuple(sorted(v)) for k, v in children.items()}),
        )

    def __contains__(self, node_id: str) -> bool:
        return node_id in self.nodes

    def _reach(self, start: Iterable[str], step: Mapping[str, tuple[str, ...]]) -> frozenset[str]:
        seen: set[str] = set()
        queue = deque(start)
        while queue:
            n = queue.popleft()
            for m in step.get(n, ()):
                if m not in seen:
                    seen.add(m)
                    queue.append(m)
        return frozenset(seen)

    def ancestors(self, node_id: str) -> frozenset[str]:
        return self._reach([node_id], self.parents)

    def descendants(self, node_id: str) -> frozenset[str]:
        return self._reach([node_id], self.children)

    def common_upstream(self, a: str, b: str) -> frozenset[str]:
        return self.ancestors(a) & self.ancestors(b)

    def roots(self) -> list[str]:
        return sorted(n for n in self.nodes if not self.parents.get(n))

    def upstream_path_count(self, node_id: str) -> int:
        """Number of distinct root-to-node paths, by dynamic programming over the ancestor set."""
        memo = self._path_counts
        if node_id in memo:
            return memo[node_id]
        scope = self.ancestors(node_id) | {node_id}
        indegree = {n: sum(1 for p in self.parents.get(n, ()) if p in scope) for n in scope}
        queue = deque(n for n, d in indegree.items() if d == 0)
        while queue:
            n = queue.popleft()
            ps = self.parents.get(n, ())
            memo[n] = 1 if not ps else sum(memo[p] for p in ps)
            for c in self.children.get(n, ()):
                if c in scope:
                    indegree[c] -= 1
                    if indegree[c] == 0:
                        queue.append(c)
        return memo[node_id]

    def upstream_paths(self, node_id: str, limit: int = 100) -> PathResult:
        """Root-to-node paths, at most `limit` of them; `truncated` says whether more exist."""
        total = self.upstream_path_count(node_id)
        found: list[tuple[str, ...]] = []
        stack = [(node_id, (node_id,))]
        while stack and len(found) < limit:
            n, suffix = stack.pop()
            ps = self.parents.get(n, ())
            if not ps:
                found.append(suffix)
                continue
            stack.extend((p, (p, *suffix)) for p in reversed(ps))
        return PathResult(paths=tuple(found), total=total, truncated=total > len(found))

    def _group(self, ids: Iterable[str]) -> list[Group]:
        buckets: dict[tuple, list[str]] = defaultdict(list)
        for n in ids:
            v = self.nodes[n]
            buckets[(v.code, v.category, self.parents.get(n, ()))].append(n)
        return [Group(code, cat, ps, tuple(sorted(members)))
                for (code, cat, ps), members in sorted(buckets.items())]

    def root_groups(self) -> list[Group]:
        return self._group(self.roots())

    def child_groups(self, node_ids: Iterable[str]) -> list[Group]:
        """Children of any of `node_ids`, grouped by (code, category, parent set) for the tree."""
        kids = {c for n in node_ids for c in self.children.get(n, ())}
        return self._group(kids)


def fold_paths(paths: Iterable[tuple[str, ...]]) -> list[dict]:
    """Fold node-first paths into a tree so shared segments next to the node are shown once."""
    root: dict = {}
    for path in paths:
        level = root
        for n in reversed(path):
            level = level.setdefault(n, {})

    def to_list(level: dict) -> list[dict]:
        return [{"id": k, "up": to_list(v)} for k, v in level.items()]

    return to_list(root)


def _load(version: int) -> Graph:
    from core.models import Edge, Node

    nodes = (NodeView(n["node_id"], n["code"], n["category"], n["zone"], n["status"],
                      MappingProxyType(n["attrs"] or {}))
             for n in Node.objects.values("node_id", "code", "category", "zone", "status", "attrs").iterator())
    edges = Edge.objects.values_list("parent_id", "child_id").iterator()
    return Graph.build(version, nodes, edges)


class GraphStore:
    """One per process. `get()` returns the current snapshot, rebuilding it if the shared version moved."""

    def __init__(self, cache=None):
        self._cache = cache or default_cache
        self._graph: Graph | None = None

    def version(self) -> int:
        v = self._cache.get(VERSION_KEY)
        if v is None:
            # Seeded from the clock so a cleared cache never repeats a version an old snapshot holds.
            self._cache.add(VERSION_KEY, time.time_ns(), timeout=None)
            v = self._cache.get(VERSION_KEY)
        return v

    def get(self) -> Graph:
        v = self.version()
        g = self._graph
        if g is None or g.version != v:
            # Version is read before loading, so a write racing the load only causes an extra rebuild.
            g = self._graph = _load(v)
        return g


def bump_version(cache=None) -> None:
    c = cache or default_cache
    try:
        c.incr(VERSION_KEY)
    except ValueError:
        c.add(VERSION_KEY, time.time_ns(), timeout=None)


def bump_version_on_commit() -> None:
    transaction.on_commit(bump_version)


store = GraphStore()


def get_graph() -> Graph:
    return store.get()
