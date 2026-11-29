"""The only write path for nodes and edges. Every write is transactional and audited."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Iterable, Literal

from django.db import transaction
from django.db.models import Q

from core.graph import bump_version_on_commit, get_graph
from core.integrity import kahn_leftover, would_create_cycle
from core.models import ChangeLog, Edge, Node
from core.registry import get_domain


class ServiceError(Exception):
    pass


class NotFound(ServiceError):
    pass


class Conflict(ServiceError):
    pass


class HierarchyError(ServiceError):
    pass


class CycleError(ServiceError):
    pass


class RestoreError(ServiceError):
    pass


AuditMode = Literal["full", "summary", "none"]
AUDIT_MODES = ("full", "summary", "none")


def _check_audit(audit: str) -> None:
    if audit not in AUDIT_MODES:
        raise ServiceError(f"audit must be one of {list(AUDIT_MODES)}")


def new_group_key() -> str:
    return uuid.uuid4().hex


def _node_state(n: Node) -> dict:
    return {"node_id": n.node_id, "code": n.code, "category": n.category, "zone": n.zone,
            "status": n.status, "attrs": n.attrs}


def _edge_id(parent_id: str, child_id: str) -> str:
    return f"{parent_id}->{child_id}"


def _audit(group_key, entity, entity_id, action, before, after, actor):
    ChangeLog.objects.create(group_key=group_key, entity=entity, entity_id=entity_id, action=action,
                             before=before, after=after, actor=actor)


def _get(node_id: str, lock: bool = False) -> Node:
    qs = Node.objects.select_for_update() if lock else Node.objects
    try:
        return qs.get(pk=node_id)
    except Node.DoesNotExist:
        raise NotFound(f"node {node_id!r} does not exist") from None


def _check_category(category: str) -> None:
    if category not in get_domain().by_key:
        raise ServiceError(f"unknown category {category!r}")


def _check_edge(parent: Node, child: Node) -> None:
    if not get_domain().can_feed(parent.category, child.category):
        raise HierarchyError(f"{parent.category} cannot feed {child.category}: "
                             f"a child must sit at its parent's level or deeper")
    if would_create_cycle(parent.node_id, child.node_id):
        raise CycleError(f"{child.node_id} already reaches {parent.node_id}; linking would create a cycle")


@transaction.atomic
def create_node(code: str, zone: str, category: str, actor: str, attrs: dict | None = None,
                group_key: str | None = None) -> Node:
    _check_category(category)
    if not code.strip() or not zone.strip():
        raise ServiceError("code and zone are required")
    node_id = get_domain().compose_id(code, zone, category)
    if Node.objects.filter(pk=node_id).exists():
        raise Conflict(f"node {node_id!r} already exists")
    n = Node.objects.create(node_id=node_id, code=code.strip(), zone=zone.strip(), category=category,
                            attrs=attrs or {})
    _audit(group_key or new_group_key(), "node", node_id, "create", None, _node_state(n), actor)
    bump_version_on_commit()
    return n


def _update(n: Node, actor: str, group_key: str, **fields) -> Node:
    before = _node_state(n)
    for k, v in fields.items():
        setattr(n, k, v)
    if _node_state(n) == before:
        return n
    n.save()
    _audit(group_key, "node", n.node_id, "update", before, _node_state(n), actor)
    bump_version_on_commit()
    return n


@transaction.atomic
def update_node(node_id: str, attrs: dict, actor: str, group_key: str | None = None) -> Node:
    if not isinstance(attrs, dict):
        raise ServiceError("attrs must be an object")
    return _update(_get(node_id, lock=True), actor, group_key or new_group_key(), attrs=attrs)


@transaction.atomic
def set_status(node_id: str, status: str, actor: str, group_key: str | None = None) -> Node:
    if status not in Node.Status.values:
        raise ServiceError(f"status must be one of {Node.Status.values}")
    return _update(_get(node_id, lock=True), actor, group_key or new_group_key(), status=status)


def _link(parent: Node, child: Node, actor: str, group_key: str) -> bool:
    if Edge.objects.filter(parent=parent, child=child).exists():
        return False
    _check_edge(parent, child)
    Edge.objects.create(parent=parent, child=child)
    _audit(group_key, "edge", _edge_id(parent.node_id, child.node_id), "create", None,
           {"parent": parent.node_id, "child": child.node_id}, actor)
    bump_version_on_commit()
    return True


def _unlink(parent_id: str, child_id: str, actor: str, group_key: str) -> bool:
    deleted, _ = Edge.objects.filter(parent_id=parent_id, child_id=child_id).delete()
    if not deleted:
        return False
    _audit(group_key, "edge", _edge_id(parent_id, child_id), "delete",
           {"parent": parent_id, "child": child_id}, None, actor)
    bump_version_on_commit()
    return True


@transaction.atomic
def link(parent_id: str, child_id: str, actor: str, group_key: str | None = None) -> bool:
    """Create parent -> child. Returns False when the edge already exists."""
    parent, child = _get(parent_id, lock=True), _get(child_id, lock=True)
    return _link(parent, child, actor, group_key or new_group_key())


@transaction.atomic
def unlink(parent_id: str, child_id: str, actor: str, group_key: str | None = None) -> bool:
    """Remove parent -> child. Returns False when there was no such edge."""
    return _unlink(parent_id, child_id, actor, group_key or new_group_key())


@dataclass(frozen=True)
class ReplaceImpact:
    old_id: str
    new_id: str
    moves: list = field(default_factory=list)
    already_present: list = field(default_factory=list)
    blockers: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.blockers


def replace_impact(old_id: str, new_id: str) -> ReplaceImpact:
    """Which edges move from the old node to the new one, and what would block the move."""
    g = get_graph()
    dom = get_domain()
    for n in (old_id, new_id):
        if n not in g:
            raise NotFound(f"node {n!r} does not exist")
    if old_id == new_id:
        return ReplaceImpact(old_id, new_id, blockers=["a node cannot replace itself"])
    new = g.nodes[new_id]
    moves, present, blockers = [], [], []
    up, down = g.ancestors(new_id), g.descendants(new_id)
    if new_id in g.ancestors(old_id) or new_id in g.descendants(old_id):
        blockers.append(f"{new_id} is upstream or downstream of {old_id}")
    for p in g.parents.get(old_id, ()):
        edge = (p, new_id)
        if new_id in g.children.get(p, ()):
            present.append(edge)
            continue
        moves.append(((p, old_id), edge))
        if not dom.can_feed(g.nodes[p].category, new.category):
            blockers.append(f"hierarchy: {p} cannot feed {new_id}")
        if p in down:
            blockers.append(f"cycle: {new_id} already reaches {p}")
    for c in g.children.get(old_id, ()):
        edge = (new_id, c)
        if c in g.children.get(new_id, ()):
            present.append(edge)
            continue
        moves.append(((old_id, c), edge))
        if not dom.can_feed(new.category, g.nodes[c].category):
            blockers.append(f"hierarchy: {new_id} cannot feed {c}")
        if c in up:
            blockers.append(f"cycle: {c} already reaches {new_id}")
    return ReplaceImpact(old_id, new_id, moves, present, blockers)


@transaction.atomic
def replace_node(old_id: str, new_id: str, actor: str) -> str:
    """Move every edge of old to new, then retire old as inactive. Returns the group key."""
    impact = replace_impact(old_id, new_id)
    if not impact.ok:
        raise ServiceError("; ".join(impact.blockers))
    gk = new_group_key()
    old, new = _get(old_id, lock=True), _get(new_id, lock=True)
    for p in list(old.parent_edges.values_list("parent_id", flat=True)):
        _unlink(p, old_id, actor, gk)
        _link(_get(p), new, actor, gk)
    for c in list(old.child_edges.values_list("child_id", flat=True)):
        _unlink(old_id, c, actor, gk)
        _link(new, _get(c), actor, gk)
    _update(old, actor, gk, status=Node.Status.INACTIVE)
    return gk


@dataclass(frozen=True)
class RemoveImpact:
    node_id: str
    edges: list = field(default_factory=list)
    new_roots: list = field(default_factory=list)
    cut_off: list = field(default_factory=list)


def remove_impact(node_id: str) -> RemoveImpact:
    """Edges that go with the node, children left without a parent, and descendants no root reaches any more."""
    g = get_graph()
    if node_id not in g:
        raise NotFound(f"node {node_id!r} does not exist")
    edges = sorted([(p, node_id) for p in g.parents.get(node_id, ())]
                   + [(node_id, c) for c in g.children.get(node_id, ())])
    new_roots = sorted(c for c in g.children.get(node_id, ()) if g.parents[c] == (node_id,))
    reached = set()
    stack = [r for r in g.roots() if r != node_id]
    while stack:
        n = stack.pop()
        if n in reached:
            continue
        reached.add(n)
        stack.extend(c for c in g.children.get(n, ()) if c != node_id)
    cut_off = sorted(d for d in g.descendants(node_id) if d not in reached)
    return RemoveImpact(node_id, edges, new_roots, cut_off)


@transaction.atomic
def remove_node(node_id: str, actor: str) -> str:
    """Delete the node and all its edges under one group key. Returns the group key."""
    n = _get(node_id, lock=True)
    gk = new_group_key()
    for p, c in list(Edge.objects.filter(parent=n).values_list("parent_id", "child_id")) + \
            list(Edge.objects.filter(child=n).values_list("parent_id", "child_id")):
        _unlink(p, c, actor, gk)
    before = _node_state(n)
    n.delete()
    _audit(gk, "node", node_id, "delete", before, None, actor)
    bump_version_on_commit()
    return gk


@dataclass(frozen=True)
class BulkResult:
    group_key: str
    created_nodes: int
    updated_nodes: int
    created_edges: int


@transaction.atomic
def bulk_load(nodes: Iterable[dict], edges: Iterable[tuple[str, str]], actor: str,
              audit: AuditMode = "full", group_key: str | None = None) -> BulkResult:
    """Upsert nodes ({code, zone, category, attrs?, status?}) and add edges given as (parent_id, child_id).

    Hierarchy is checked per edge and cycles once over the whole resulting graph, all before any write.
    Pass one `group_key` to several calls so a chunked load restores as one group.
    """
    _check_audit(audit)
    dom = get_domain()
    incoming: dict[str, dict] = {}
    for spec in nodes:
        _check_category(spec["category"])
        nid = dom.compose_id(spec["code"], spec["zone"], spec["category"])
        incoming[nid] = {"node_id": nid, "code": spec["code"].strip(), "zone": spec["zone"].strip(),
                         "category": spec["category"], "status": spec.get("status", Node.Status.ACTIVE),
                         "attrs": spec.get("attrs") or {}}
    existing = {n.node_id: n for n in Node.objects.select_for_update().filter(pk__in=list(incoming))}
    for nid, cur in existing.items():
        if cur.category != incoming[nid]["category"]:
            raise Conflict(f"{nid} is a {cur.category}; a load cannot make it a {incoming[nid]['category']}")
    categories = dict(Node.objects.exclude(pk__in=list(incoming)).values_list("node_id", "category"))
    categories.update({k: v["category"] for k, v in incoming.items()})

    have = set(Edge.objects.values_list("parent_id", "child_id"))
    new_edges = []
    for p, c in dict.fromkeys(tuple(e) for e in edges):
        if (p, c) in have:
            continue
        for n in (p, c):
            if n not in categories:
                raise NotFound(f"edge {p} -> {c}: node {n!r} does not exist")
        if p == c:
            raise CycleError(f"self-loop on {p}")
        if not dom.can_feed(categories[p], categories[c]):
            raise HierarchyError(f"{p} ({categories[p]}) cannot feed {c} ({categories[c]})")
        new_edges.append((p, c))
    stuck = kahn_leftover(categories, have | set(new_edges))
    if stuck:
        raise CycleError(f"the load would leave {len(stuck)} nodes on or behind a cycle, e.g. {stuck[:5]}")

    gk = group_key or new_group_key()
    full = audit == "full"
    to_create, updated = [], 0
    for nid, state in incoming.items():
        cur = existing.get(nid)
        if cur is None:
            to_create.append(Node(**state))
            if full:
                _audit(gk, "node", nid, "create", None, state, actor)
        elif _node_state(cur) != state:
            if full:
                _update(cur, actor, gk, status=state["status"], attrs=state["attrs"])
            else:
                cur.status, cur.attrs = state["status"], state["attrs"]
                cur.save()
            updated += 1
    Node.objects.bulk_create(to_create, batch_size=1000)
    Edge.objects.bulk_create([Edge(parent_id=p, child_id=c) for p, c in new_edges], batch_size=1000)
    if full:
        for p, c in new_edges:
            _audit(gk, "edge", _edge_id(p, c), "create", None, {"parent": p, "child": c}, actor)
    elif audit == "summary":
        _audit(gk, "batch", f"bulk_load:{gk}", "bulk", None,
               {"created_nodes": len(to_create), "updated_nodes": updated, "created_edges": len(new_edges)},
               actor)
    bump_version_on_commit()
    return BulkResult(gk, len(to_create), updated, len(new_edges))


@dataclass(frozen=True)
class ZoneRemoval:
    group_key: str
    removed_nodes: int
    removed_edges: int


@transaction.atomic
def remove_zone(zone: str, actor: str, audit: AuditMode = "full", group_key: str | None = None) -> ZoneRemoval:
    """Delete every node of a zone and every edge touching one, under one group key.

    A full audit records each edge, then each node, so `restore` brings nodes back before their edges.
    """
    _check_audit(audit)
    gk = group_key or new_group_key()
    nodes = list(Node.objects.select_for_update().filter(zone=zone).order_by("node_id"))
    edges_qs = Edge.objects.filter(Q(parent__zone=zone) | Q(child__zone=zone))
    edges = sorted(edges_qs.values_list("parent_id", "child_id"))
    if not nodes and not edges:
        return ZoneRemoval(gk, 0, 0)
    if audit == "full":
        ChangeLog.objects.bulk_create(
            [ChangeLog(group_key=gk, entity="edge", entity_id=_edge_id(p, c), action="delete",
                       before={"parent": p, "child": c}, after=None, actor=actor) for p, c in edges]
            + [ChangeLog(group_key=gk, entity="node", entity_id=n.node_id, action="delete",
                         before=_node_state(n), after=None, actor=actor) for n in nodes],
            batch_size=1000)
    elif audit == "summary":
        _audit(gk, "batch", f"remove_zone:{zone}", "bulk", None,
               {"removed_nodes": len(nodes), "removed_edges": len(edges)}, actor)
    edges_qs.delete()
    Node.objects.filter(zone=zone).delete()
    bump_version_on_commit()
    return ZoneRemoval(gk, len(nodes), len(edges))


def _restore_one(row: ChangeLog, actor: str, gk: str) -> None:
    """Undo one change by comparing the current state with the recorded one, so a repeat is a no-op."""
    if row.entity == "edge":
        state = row.before or row.after
        p, c = state["parent"], state["child"]
        if row.action == "create":
            _unlink(p, c, actor, gk)
        elif not Edge.objects.filter(parent_id=p, child_id=c).exists():
            parent, child = Node.objects.filter(pk=p).first(), Node.objects.filter(pk=c).first()
            if parent is None or child is None:
                raise RestoreError(f"cannot restore edge {p} -> {c}: an endpoint no longer exists")
            _link(parent, child, actor, gk)
        return
    current = Node.objects.select_for_update().filter(pk=row.entity_id).first()
    if row.action == "create":
        if current is not None:
            if current.parent_edges.exists() or current.child_edges.exists():
                raise RestoreError(f"cannot undo creation of {row.entity_id}: it has edges added later")
            before = _node_state(current)
            current.delete()
            _audit(gk, "node", row.entity_id, "delete", before, None, actor)
            bump_version_on_commit()
    elif row.action == "delete":
        if current is None:
            n = Node.objects.create(**row.before)
            _audit(gk, "node", n.node_id, "create", None, _node_state(n), actor)
            bump_version_on_commit()
    elif current is None:
        raise RestoreError(f"cannot restore {row.entity_id}: it no longer exists")
    else:
        _update(current, actor, gk, status=row.before["status"], attrs=row.before["attrs"])


@transaction.atomic
def restore(group_key: str, actor: str) -> str:
    """Undo every change of a group, newest first, under a new group key. Returns that key."""
    rows = list(ChangeLog.objects.filter(group_key=group_key).order_by("-id"))
    if not rows:
        raise NotFound(f"no changes under group {group_key!r}")
    if any(r.entity == "batch" for r in rows):
        raise RestoreError("a summary-audited bulk load has no per-record history and cannot be restored")
    gk = new_group_key()
    for row in rows:
        _restore_one(row, actor, gk)
    return gk
