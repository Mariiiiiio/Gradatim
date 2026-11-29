"""Read-only JSON graph API. Session auth via the login middleware; JSON via DjangoJSONEncoder."""
from django.core.serializers.json import DjangoJSONEncoder
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.graph import get_graph
from core.models import Node
from core.views import search_nodes

MAX_LIMIT = 1000


def ok(data):
    return JsonResponse(data, encoder=DjangoJSONEncoder, json_dumps_params={"ensure_ascii": False})


def missing(node_id):
    return JsonResponse({"error": f"node {node_id!r} does not exist"}, status=404)


def limit_of(request, default):
    try:
        return max(1, min(int(request.GET.get("limit", default)), MAX_LIMIT))
    except ValueError:
        return default


def id_list(ids):
    ids = sorted(ids)
    return {"ids": ids, "total": len(ids)}


@require_GET
def node(request, node_id):
    g = get_graph()
    row = Node.objects.filter(pk=node_id).values("node_id", "code", "category", "zone", "status", "attrs",
                                                 "created_at", "updated_at").first()
    if row is None:
        return missing(node_id)
    return ok({**row, "parents": list(g.parents.get(node_id, ())), "children": list(g.children.get(node_id, ()))})


@require_GET
def ancestors(request, node_id):
    g = get_graph()
    if node_id not in g:
        return missing(node_id)
    return ok({"node": node_id, **id_list(g.ancestors(node_id))})


@require_GET
def descendants(request, node_id):
    g = get_graph()
    if node_id not in g:
        return missing(node_id)
    return ok({"node": node_id, **id_list(g.descendants(node_id))})


@require_GET
def common_upstream(request):
    g = get_graph()
    a, b = request.GET.get("a", ""), request.GET.get("b", "")
    for n in (a, b):
        if n not in g:
            return missing(n)
    return ok({"a": a, "b": b, **id_list(g.common_upstream(a, b))})


@require_GET
def upstream_paths(request, node_id):
    g = get_graph()
    if node_id not in g:
        return missing(node_id)
    res = g.upstream_paths(node_id, limit=limit_of(request, 100))
    return ok({"node": node_id, "paths": [list(p) for p in res.paths], "total": res.total,
               "truncated": res.truncated})


@require_GET
def roots(request):
    return ok(id_list(get_graph().roots()))


@require_GET
def search(request):
    rows, total, truncated = search_nodes(request.GET.get("q", "").strip(), request.GET.get("category", ""),
                                          request.GET.get("zone", ""), limit=limit_of(request, 50))
    return ok({"results": [{"node_id": n.node_id, "code": n.code, "category": n.category, "zone": n.zone,
                            "status": n.status} for n in rows],
               "total": total, "truncated": truncated})
