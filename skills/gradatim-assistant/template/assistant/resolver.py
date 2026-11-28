"""Turn a typed code into node IDs: exact node ID, then exact code in any zone, then prefix.

A prefix that ends at a separator ("ABC-1" against "ABC-1-X") outranks one that runs into more
characters ("ABC-1" against "ABC-10"); the second kind is used only when the first finds nothing.
"""
from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from enum import Enum

from core.graph import Graph

SEPARATORS = "-._"


class Match(str, Enum):
    FOUND = "found"
    AMBIGUOUS = "ambiguous"
    MISSING = "missing"


@dataclass(frozen=True)
class Resolution:
    query: str
    match: Match
    node_ids: tuple[str, ...]


@dataclass(frozen=True)
class Index:
    version: int
    by_id: dict[str, tuple[str, ...]]
    by_code: dict[str, tuple[str, ...]]
    zones: dict[str, str]
    keys: tuple[tuple[str, str], ...]

    @classmethod
    def build(cls, g: Graph) -> Index:
        by_id, by_code, zones = defaultdict(list), defaultdict(list), {}
        for n in g.nodes.values():
            by_id[n.node_id.casefold()].append(n.node_id)
            by_code[n.code.casefold()].append(n.node_id)
            zones[n.zone.casefold()] = n.zone
        keys = sorted({(k, nid) for k, ids in by_id.items() for nid in ids}
                      | {(k, nid) for k, ids in by_code.items() for nid in ids})
        return cls(g.version, {k: tuple(sorted(v)) for k, v in by_id.items()},
                   {k: tuple(sorted(v)) for k, v in by_code.items()}, zones, tuple(keys))

    def prefixed(self, prefix: str) -> tuple[set[str], set[str]]:
        """Node IDs whose ID or code starts with `prefix`, split into (at a separator, mid-word)."""
        at_separator, mid_word = set(), set()
        i = bisect_left(self.keys, (prefix, ""))
        while i < len(self.keys) and self.keys[i][0].startswith(prefix):
            key, nid = self.keys[i]
            if len(key) > len(prefix):
                (at_separator if key[len(prefix)] in SEPARATORS else mid_word).add(nid)
            i += 1
        return at_separator, mid_word


_cache: dict[str, Index] = {}


def index_for(g: Graph) -> Index:
    idx = _cache.get("current")
    if idx is None or idx.version != g.version:
        idx = _cache["current"] = Index.build(g)
    return idx


def _narrow(ids, g: Graph, categories: tuple[str, ...], zone: str | None) -> tuple[str, ...]:
    ids = sorted(set(ids))
    for keep in (lambda n: n.category in categories if categories else True,
                 lambda n: n.zone == zone if zone else True):
        narrowed = [i for i in ids if keep(g.nodes[i])]
        ids = narrowed or ids
    return tuple(ids)


def resolve(query: str, g: Graph, categories: tuple[str, ...] = (), zone: str | None = None) -> Resolution:
    idx = index_for(g)
    key = query.casefold()
    at_separator, mid_word = idx.prefixed(key)
    for stage in (idx.by_id.get(key), idx.by_code.get(key), at_separator, mid_word):
        if stage:
            ids = _narrow(stage, g, categories, zone)
            return Resolution(query, Match.FOUND if len(ids) == 1 else Match.AMBIGUOUS, ids)
    return Resolution(query, Match.MISSING, ())


def zone_named(query: str, g: Graph) -> str | None:
    """The zone `query` names, if it names one and is not itself a node ID or code."""
    idx = index_for(g)
    key = query.casefold()
    if key in idx.by_id or key in idx.by_code:
        return None
    return idx.zones.get(key)
