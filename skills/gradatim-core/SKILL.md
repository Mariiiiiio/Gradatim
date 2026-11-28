---
name: gradatim-core
description: "Explain, operate or extend the core of a generated Gradatim project: the node/edge model, the in-memory graph snapshot, the audited write services (link, replace, remove, bulk load, restore), integrity checks, roles and the read API. Use when working inside a generated project's core app or answering how its queries and guards behave. 說明、操作或擴充 Gradatim 專案的核心：節點與邊、記憶體圖快照、具稽核的寫入服務、完整性檢查、角色權限與查詢 API。"
---

# Gradatim core

The `core` app is in every generated project. Its code lives in `template/` and is copied as is.

## Where things are

| Need | Use |
|---|---|
| Domain rules (levels, IDs, columns) | `core.registry.get_domain()`; never rebuild these rules |
| Upstream, downstream, shared upstream, roots, path counts, tree groups | `core.graph.get_graph()` |
| Any write to nodes or edges | `core.services`; nothing else writes `Node` or `Edge` |
| Chunked loads that restore as one | `bulk_load(..., group_key=...)`; `remove_zone(zone, ...)` deletes a zone under the same key |
| Header link from an optional app | `nav = (label, url_name, role)` on its `AppConfig` |
| Graph health | `core.integrity.run_all()`, `python manage.py integrity_check` (non-zero exit on problems) |
| Demo data | `python manage.py seed_demo` (idempotent) |
| Read API (session auth) | `/api/graph/{node,ancestors,descendants,upstream-paths}/<id>/`, `/api/graph/common-upstream/?a=&b=`, `/api/graph/roots/`, `/api/graph/search/?q=` |
| Users and roles | Django admin; role lives on the user's Profile (`viewer`, `editor`, `admin`) |

## Rules when extending

- Write through `core.services`. Each call is one transaction with one audit trail, and it bumps the graph version after commit. A raw ORM write leaves every process on a stale snapshot.
- Group or aggregate from the snapshot, not with SQL string aggregation (MySQL `GROUP_CONCAT` truncates at 1024 bytes).
- Keep cycle checks as the single recursive CTE in `core.integrity.would_create_cycle`, and keep whole-graph scans on Kahn peeling.
- Any list you cap must return `truncated` and the total.
- Guard views with `core.auth.require_role`; it answers HTMX and API callers with 401/403 they can act on.

After a change, run `python manage.py test verify` on both databases (the `gradatim-verify` skill).

---

## 中文摘要

所有寫入都經過 `core.services`（單一交易、單一稽核、提交後更新圖版本）；查詢用 `core.graph.get_graph()`；領域規則只透過 `core.registry.get_domain()`。修改後須在兩種資料庫上執行 `python manage.py test verify`。
