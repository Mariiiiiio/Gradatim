"""Answer one question from the core graph snapshot, inside the read-only scope, and log it.

Every answer has the same shape: {status, intent, speech, blocks, data, truncated, total, lang}.
Any list that is capped says so with `truncated` and carries the full `total`.
"""
from __future__ import annotations

import logging
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from enum import Enum

from django.db.models import Q

from assistant.intents import ARITY, Intent, Parsed, lexicon, parse
from assistant.models import QuestionLog
from assistant.readonly import readonly_scope
from assistant.resolver import Match, resolve, zone_named
from core.graph import Graph, fold_paths, get_graph
from core.models import ChangeLog
from core.registry import category_label
from core.views import search_nodes

log = logging.getLogger(__name__)

MAX_QUESTION = 500
PATH_LIMIT = 100
LIST_LIMIT = 500
SEARCH_LIMIT = 50
CHANGE_LIMIT = 50
CANDIDATE_LIMIT = 20


class Status(str, Enum):
    OK = "ok"
    REFUSED = "refused"
    AMBIGUOUS = "ambiguous"
    NOT_FOUND = "not_found"
    NEED_INPUT = "need_input"
    UNKNOWN = "unknown"
    ERROR = "error"


SPEECH = {
    "refused": {
        "en": "I can only read the graph. Make changes on the editing pages, where every write is audited.",
        "zh-TW": "我只能查詢，不能修改資料。如需變更請使用編輯頁面，所有寫入都會留下稽核紀錄。",
    },
    "unknown": {
        "en": "Ask about a node by its code, for example: upstream of X, impact of X, what do X and Y share, "
              "change log of X, or list all <category>.",
        "zh-TW": "請用節點代碼提問，例如：X 的上游、X 的下游影響、X 和 Y 的共同上游、X 的變更紀錄、列出所有<類別>。",
    },
    "not_found": {"en": "No node matches “{q}”.", "zh-TW": "找不到符合「{q}」的節點。"},
    "ambiguous": {"en": "“{q}” matches {n} nodes. Which one do you mean?",
                  "zh-TW": "「{q}」符合 {n} 個節點，請指定其中一個。"},
    "need_one": {"en": "Ask about one node at a time.", "zh-TW": "請一次只指定一個節點。"},
    "need_node": {"en": "Which node? Add its code to the question.", "zh-TW": "請在問題中加上節點代碼。"},
    "need_two": {"en": "Name two nodes to compare, for example: what do X and Y share.",
                 "zh-TW": "請指定兩個節點，例如：X 和 Y 的共同上游。"},
    "path_root": {"en": "{node} is a root; nothing is upstream of it.", "zh-TW": "{node} 是根節點，沒有上游。"},
    "path": {"en": "{node} has {total} upstream path(s) through {k} upstream node(s).",
             "zh-TW": "{node} 有 {total} 條上游路徑，經過 {k} 個上游節點。"},
    "impact": {"en": "{total} node(s) are downstream of {node}{breakdown}.",
               "zh-TW": "{node} 的下游共有 {total} 個節點{breakdown}。"},
    "relationship": {"en": "{a} and {b} share {total} upstream node(s){closest}.",
                     "zh-TW": "{a} 與 {b} 共有 {total} 個共同上游節點{closest}。"},
    "closest": {"en": "; the closest: {ids}", "zh-TW": "，最接近的是：{ids}"},
    "search": {"en": "Found {total} node(s).", "zh-TW": "找到 {total} 個節點。"},
    "change_log": {"en": "{total} recorded change(s){scope}.", "zh-TW": "{scope}共有 {total} 筆變更紀錄。"},
    "change_scope": {"en": " for {node}", "zh-TW": "{node} "},
    "truncated": {"en": " Showing the first {shown} of {total}.", "zh-TW": " 僅顯示前 {shown} 筆，共 {total} 筆。"},
    "error": {"en": "The assistant could not answer right now.", "zh-TW": "助理目前無法回答，請稍後再試。"},
}


def say(key: str, lang: str, **kw) -> str:
    return SPEECH[key][lang].format(**kw)


@dataclass
class Answer:
    status: Status
    intent: Intent
    speech: str
    lang: str
    blocks: list[dict] = field(default_factory=list)
    data: dict = field(default_factory=dict)
    truncated: bool = False
    total: int = 0

    def as_dict(self) -> dict:
        d = asdict(self)
        d.update(status=self.status.value, intent=self.intent.value)
        return d


def _capped(items, limit):
    items = list(items)
    return items[:limit], len(items), len(items) > limit


def _with_note(speech: str, lang: str, shown: int, total: int, truncated: bool) -> str:
    return speech + (say("truncated", lang, shown=shown, total=total) if truncated else "")


def _node_item(g: Graph, nid: str, lang: str) -> dict:
    n = g.nodes[nid]
    return {"node_id": n.node_id, "code": n.code, "category": n.category,
            "label": category_label(n.category, lang), "zone": n.zone, "status": n.status}


def _nodes_block(g: Graph, ids, lang: str, title: str, total: int, truncated: bool) -> dict:
    return {"type": "nodes", "title": title, "items": [_node_item(g, i, lang) for i in ids],
            "total": total, "truncated": truncated}


@dataclass(frozen=True)
class Ask:
    parsed: Parsed
    graph: Graph
    nodes: tuple[str, ...]
    zone: str | None

    @property
    def lang(self) -> str:
        return self.parsed.lang


def _answer(ask: Ask, status: Status, speech: str, **kw) -> Answer:
    return Answer(status, ask.parsed.intent, speech, ask.lang, **kw)


def _path(ask: Ask) -> Answer:
    g, node = ask.graph, ask.nodes[0]
    res = g.upstream_paths(node, limit=PATH_LIMIT)
    upstream = g.ancestors(node)
    if not upstream:
        speech = say("path_root", ask.lang, node=node)
    else:
        speech = say("path", ask.lang, node=node, total=res.total, k=len(upstream))
    speech = _with_note(speech, ask.lang, len(res.paths), res.total, res.truncated)
    return _answer(ask, Status.OK, speech,
                   blocks=[{"type": "tree", "node": node, "tree": fold_paths(res.paths),
                            "total": res.total, "truncated": res.truncated}],
                   data={"node": node, "paths": [list(p) for p in res.paths], "upstream_count": len(upstream)},
                   truncated=res.truncated, total=res.total)


def _breakdown(g: Graph, ids, lang: str) -> str:
    counts = Counter(g.nodes[i].category for i in ids)
    parts = [f"{n} {category_label(c, lang)}" for c, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    if not parts:
        return ""
    return f" ({', '.join(parts)})" if lang == "en" else f"（{'、'.join(parts)}）"


def _impact(ask: Ask) -> Answer:
    g, node = ask.graph, ask.nodes[0]
    every = sorted(g.descendants(node))
    shown, total, truncated = _capped(every, LIST_LIMIT)
    speech = say("impact", ask.lang, node=node, total=total, breakdown=_breakdown(g, every, ask.lang))
    return _answer(ask, Status.OK, _with_note(speech, ask.lang, len(shown), total, truncated),
                   blocks=[_nodes_block(g, shown, ask.lang, "downstream", total, truncated)],
                   data={"node": node, "descendants": shown,
                         "by_category": dict(Counter(g.nodes[i].category for i in every))},
                   truncated=truncated, total=total)


def _relationship(ask: Ask) -> Answer:
    g, (a, b) = ask.graph, ask.nodes
    common = g.common_upstream(a, b)
    closest = sorted(n for n in common if not set(g.children.get(n, ())) & common)
    shown, total, truncated = _capped(sorted(common), LIST_LIMIT)
    near = say("closest", ask.lang, ids=", ".join(closest[:5])) if closest else ""
    speech = say("relationship", ask.lang, a=a, b=b, total=total, closest=near)
    return _answer(ask, Status.OK, _with_note(speech, ask.lang, len(shown), total, truncated),
                   blocks=[_nodes_block(g, shown, ask.lang, "shared upstream", total, truncated)],
                   data={"a": a, "b": b, "common": shown, "closest": closest},
                   truncated=truncated, total=total)


def _search(ask: Ask) -> Answer:
    g, p = ask.graph, ask.parsed
    if ask.nodes:
        shown, total, truncated = list(ask.nodes), len(ask.nodes), False
    else:
        rows, total, truncated = search_nodes(p.terms[0] if p.terms else "", p.categories[0] if p.categories else "",
                                              ask.zone or "", limit=SEARCH_LIMIT)
        shown = [r.node_id for r in rows if r.node_id in g]
    items = [{**_node_item(g, i, ask.lang), "parents": len(g.parents.get(i, ())),
              "children": len(g.children.get(i, ()))} for i in shown]
    speech = _with_note(say("search", ask.lang, total=total), ask.lang, len(shown), total, truncated)
    if not total:
        speech += " " + say("unknown", ask.lang)
    return _answer(ask, Status.OK, speech,
                   blocks=[{"type": "nodes", "title": "results", "items": items, "total": total,
                            "truncated": truncated}],
                   data={"results": items}, truncated=truncated, total=total)


def _change_log(ask: Ask) -> Answer:
    qs = ChangeLog.objects.order_by("-id")
    node = ask.nodes[0] if ask.nodes else None
    if node:
        qs = qs.filter(Q(entity_id=node) | Q(entity_id__startswith=f"{node}->") | Q(entity_id__endswith=f"->{node}"))
    total = qs.count()
    rows = list(qs.values("at", "actor", "entity", "entity_id", "action", "group_key")[:CHANGE_LIMIT])
    truncated = total > len(rows)
    scope = say("change_scope", ask.lang, node=node) if node else ""
    speech = _with_note(say("change_log", ask.lang, total=total, scope=scope), ask.lang, len(rows), total, truncated)
    return _answer(ask, Status.OK, speech,
                   blocks=[{"type": "changes", "items": rows, "total": total, "truncated": truncated}],
                   data={"node": node, "changes": rows}, truncated=truncated, total=total)


HANDLERS = {
    Intent.PATH: _path,
    Intent.IMPACT: _impact,
    Intent.RELATIONSHIP: _relationship,
    Intent.SEARCH: _search,
    Intent.CHANGE_LOG: _change_log,
}


def _candidates(g: Graph, ids, lang: str) -> list[dict]:
    shown, total, truncated = _capped(ids, CANDIDATE_LIMIT)
    return [{"type": "candidates", "items": [_node_item(g, i, lang) for i in shown], "total": total,
             "truncated": truncated}]


def _answer_read(p: Parsed) -> Answer:
    if p.intent is Intent.UNKNOWN:
        return Answer(Status.UNKNOWN, p.intent, say("unknown", p.lang), p.lang)
    g = get_graph()
    zone = next((z for t in p.codes if (z := zone_named(t.text, g))), None)
    nodes: list[str] = []
    for tok in p.codes:
        if zone and tok.text.casefold() == zone.casefold():
            continue
        r = resolve(tok.text, g, p.categories, zone)
        if r.match is Match.MISSING:
            if tok.strong:
                return Answer(Status.NOT_FOUND, p.intent, say("not_found", p.lang, q=tok.text), p.lang,
                              data={"query": tok.text})
            continue
        if r.match is Match.AMBIGUOUS:
            blocks = _candidates(g, r.node_ids, p.lang)
            return Answer(Status.AMBIGUOUS, p.intent, say("ambiguous", p.lang, q=tok.text, n=len(r.node_ids)),
                          p.lang, blocks=blocks, data={"query": tok.text, "candidates": list(r.node_ids)},
                          truncated=blocks[0]["truncated"], total=len(r.node_ids))
        if r.node_ids[0] not in nodes:
            nodes.append(r.node_ids[0])
    low, high = ARITY[p.intent]
    if len(nodes) < low or (high is not None and len(nodes) > high):
        key = "need_two" if p.intent is Intent.RELATIONSHIP else ("need_node" if len(nodes) < low else "need_one")
        return Answer(Status.NEED_INPUT, p.intent, say(key, p.lang), p.lang,
                      blocks=_candidates(g, nodes, p.lang) if nodes else [], data={"nodes": nodes})
    return HANDLERS[p.intent](Ask(p, g, tuple(nodes), zone))


def answer(p: Parsed) -> Answer:
    if p.intent is Intent.WRITE:
        return Answer(Status.REFUSED, p.intent, say("refused", p.lang), p.lang, data={"keywords": list(p.keywords)})
    with readonly_scope():
        return _answer_read(p)


def ask(question: str, actor: str, channel: str) -> Answer:
    """Parse, refuse writes before any query, answer read-only, then log the question on the default connection."""
    started = time.perf_counter()
    p = parse(question[:MAX_QUESTION], lexicon())
    try:
        result = answer(p)
    except Exception:
        log.exception("assistant failed on %r", p.text)
        result = Answer(Status.ERROR, p.intent, say("error", p.lang), p.lang)
    QuestionLog.objects.create(actor=actor[:150], channel=channel, question=p.text[:MAX_QUESTION],
                               intent=p.intent.value, status=result.status.value,
                               latency_ms=round((time.perf_counter() - started) * 1000))
    return result
