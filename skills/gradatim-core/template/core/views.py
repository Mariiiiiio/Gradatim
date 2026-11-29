import json
from collections import Counter

from django.contrib import messages
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from core import integrity, services
from core.auth import is_htmx, require_role, toast
from core.graph import fold_paths, get_graph
from core.models import ChangeLog, Node
from core.registry import get_domain

SEARCH_LIMIT = 50
PATH_LIMIT = 50
DOWNSTREAM_LIMIT = 200


def actor(request) -> str:
    return request.user.get_username()


def done(request, url: str):
    if is_htmx(request):
        resp = HttpResponse(status=204)
        resp["HX-Redirect"] = url
        return resp
    return redirect(url)


def failed(request, err: Exception, url: str):
    if is_htmx(request):
        resp = HttpResponse(status=422)
        resp["HX-Trigger"] = toast(str(err))
        return resp
    messages.error(request, str(err))
    return redirect(url)


def node_or_404(node_id: str):
    g = get_graph()
    if node_id not in g:
        raise Http404(f"node {node_id} does not exist")
    return g, g.nodes[node_id]


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


@require_GET
def dashboard(request):
    g = get_graph()
    by_cat = Counter(n.category for n in g.nodes.values())
    categories = [(c.key, by_cat.get(c.key, 0)) for c in get_domain().categories]
    return render(request, "core/dashboard.html", {
        "categories": categories,
        "node_count": len(g.nodes),
        "edge_count": sum(len(ps) for ps in g.parents.values()),
        "root_count": len(g.roots()),
        "report": integrity.run_all(),
    })


def search_nodes(q: str, category: str = "", zone: str = "", limit: int = SEARCH_LIMIT):
    qs = Node.objects.order_by("node_id")
    if q:
        qs = qs.filter(Q(node_id__icontains=q) | Q(code__icontains=q))
    if category:
        qs = qs.filter(category=category)
    if zone:
        qs = qs.filter(zone=zone)
    total = qs.count()
    rows = list(qs[:limit])
    return rows, total, total > len(rows)


@require_GET
def search(request):
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    rows, total, truncated = search_nodes(q, category, request.GET.get("zone", ""))
    ctx = {"q": q, "category": category, "rows": rows, "total": total, "truncated": truncated,
           "categories": get_domain().categories}
    tpl = "core/_search_results.html" if is_htmx(request) else "core/search.html"
    return render(request, tpl, ctx)


@require_GET
def tree(request):
    return render(request, "core/tree.html", {"groups": get_graph().root_groups()})


@require_GET
def tree_children(request):
    g = get_graph()
    ids = [i for i in request.GET.getlist("id") if i in g]
    return render(request, "core/_tree_groups.html", {"groups": g.child_groups(ids)})


@require_GET
def node_detail(request, node_id):
    g, node = node_or_404(node_id)
    paths = g.upstream_paths(node_id, limit=PATH_LIMIT)
    down = sorted(g.descendants(node_id))
    return render(request, "core/node_detail.html", {
        "node": node,
        "attrs_json": json.dumps(dict(node.attrs), ensure_ascii=False, indent=1),
        "parents": [g.nodes[p] for p in g.parents.get(node_id, ())],
        "children": [g.nodes[c] for c in g.children.get(node_id, ())],
        "paths": paths,
        "folded": fold_paths(paths.paths),
        "downstream": [g.nodes[d] for d in down[:DOWNSTREAM_LIMIT]],
        "downstream_total": len(down),
        "downstream_truncated": len(down) > DOWNSTREAM_LIMIT,
        "categories": get_domain().categories,
    })


@require_role("editor")
def node_new(request):
    dom = get_domain()
    if request.method == "POST":
        try:
            attrs = json.loads(request.POST.get("attrs") or "{}")
            n = services.create_node(request.POST.get("code", ""), request.POST.get("zone", ""),
                                     request.POST.get("category", ""), actor(request), attrs=attrs)
        except (services.ServiceError, json.JSONDecodeError) as e:
            return failed(request, e, reverse("node_new"))
        return done(request, reverse("node_detail", args=[n.node_id]))
    return render(request, "core/node_new.html", {"categories": dom.categories})


@require_POST
@require_role("editor")
def node_attrs(request, node_id):
    url = reverse("node_detail", args=[node_id])
    try:
        services.update_node(node_id, json.loads(request.POST.get("attrs") or "{}"), actor(request))
    except (services.ServiceError, json.JSONDecodeError) as e:
        return failed(request, e, url)
    return done(request, url)


@require_POST
@require_role("editor")
def node_status(request, node_id):
    url = reverse("node_detail", args=[node_id])
    try:
        services.set_status(node_id, request.POST.get("status", ""), actor(request))
    except services.ServiceError as e:
        return failed(request, e, url)
    return done(request, url)


@require_POST
@require_role("editor")
def node_link(request, node_id):
    url = reverse("node_detail", args=[node_id])
    other = request.POST.get("other", "").strip()
    parent, child = (other, node_id) if request.POST.get("direction") == "parent" else (node_id, other)
    try:
        services.link(parent, child, actor(request))
    except services.ServiceError as e:
        return failed(request, e, url)
    return done(request, url)


@require_POST
@require_role("editor")
def node_unlink(request, node_id):
    url = reverse("node_detail", args=[node_id])
    try:
        services.unlink(request.POST.get("parent", ""), request.POST.get("child", ""), actor(request))
    except services.ServiceError as e:
        return failed(request, e, url)
    return done(request, url)


@require_GET
@require_role("editor")
def replace_preview(request, node_id):
    try:
        impact = services.replace_impact(node_id, request.GET.get("new_id", "").strip())
    except services.NotFound as e:
        return render(request, "core/_impact_error.html", {"error": e})
    return render(request, "core/_replace_impact.html", {"impact": impact})


@require_POST
@require_role("editor")
def node_replace(request, node_id):
    new_id = request.POST.get("new_id", "").strip()
    try:
        services.replace_node(node_id, new_id, actor(request))
    except services.ServiceError as e:
        return failed(request, e, reverse("node_detail", args=[node_id]))
    return done(request, reverse("node_detail", args=[new_id]))


@require_GET
@require_role("editor")
def remove_preview(request, node_id):
    node_or_404(node_id)
    return render(request, "core/_remove_impact.html", {"impact": services.remove_impact(node_id)})


@require_POST
@require_role("editor")
def node_remove(request, node_id):
    try:
        gk = services.remove_node(node_id, actor(request))
    except services.ServiceError as e:
        return failed(request, e, reverse("node_detail", args=[node_id]))
    messages.success(request, f"Removed {node_id}. Restore it from the change log (group {gk[:8]}).")
    return done(request, reverse("changes"))


@require_GET
@require_role("editor")
def changes(request):
    rows = list(ChangeLog.objects.order_by("-id")[:300])
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r.group_key, []).append(r)
    return render(request, "core/changes.html", {"groups": groups.items(), "shown": len(rows),
                                                 "total": ChangeLog.objects.count()})


@require_POST
@require_role("editor")
def changes_restore(request, group_key):
    try:
        services.restore(group_key, actor(request))
    except services.ServiceError as e:
        return failed(request, e, reverse("changes"))
    messages.success(request, f"Restored group {group_key[:8]}.")
    return done(request, reverse("changes"))

