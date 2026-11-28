---
name: gradatim-assistant
description: "Add, operate or extend the assistant module of a generated Gradatim project: a rule-based English and Traditional Chinese query assistant (search, upstream path, downstream impact, shared upstream, change log) whose reads run on a SELECT-only database account, plus the optional external chat track. Use when generating a project with --modules ...,assistant, setting up its read-only account, tuning its keyword tables, or answering why it refuses a question. 新增、操作或擴充 Gradatim 專案的查詢助理模組：以規則解析中英文問題（搜尋、上游路徑、下游影響、共同上游、變更紀錄），讀取只走唯讀資料庫帳號，並可選擇加開外部對話通道。產生含 assistant 的專案、設定唯讀帳號、調整關鍵字表或說明為何拒答時使用。"
---

# Gradatim assistant

The `assistant` app answers questions about the graph in English or Traditional Chinese. It parses with keyword tables and uses no model and no network calls. It only reads. A write question is refused, and the database account it reads through cannot write anyway. Its code lives in `template/` and is copied as is.

## Enable it

```
python skills/gradatim-build/scripts/generate.py --domain my.yaml --out OUT --db mysql --modules core,assistant
```

Add `--assistant-external` for the external chat track. The generator refuses that flag without the assistant module. Then, in the project:

```
export ASSISTANT_DB_USER=gradatim_ro ASSISTANT_DB_PASSWORD=...
python manage.py migrate
python manage.py setup_readonly_role      # idempotent; creates or updates the account, then proves it cannot write
python manage.py test verify
```

`setup_readonly_role` runs as the main `DB_USER`, which needs the right to create accounts. On MySQL it also grants SELECT on the test database name, so `manage.py test` can connect before any test runs.

| Env | Meaning |
|---|---|
| `ASSISTANT_DB_USER`, `ASSISTANT_DB_PASSWORD` | SELECT-only account behind the `assistant_ro` alias. Must differ from `DB_USER` (check `assistant.E002`). |
| `ASSISTANT_API_KEY` | Enables `X-Api-Key` callers. Empty means no key works. |
| `DIRECTLINE_SECRET`, `DIRECTLINE_TOKEN_URL` | External track only. The secret stays on the server. |

## What it adds

| Need | Use |
|---|---|
| Ask a question | `POST /api/assistant/ask` with `{"question": "..."}`. The login session plus CSRF, or an `X-Api-Key` header. |
| Answer shape | `{status, intent, speech, lang, blocks[], data, truncated, total}`. `status` is one of `ok`, `refused`, `ambiguous`, `not_found`, `need_input`, `unknown`, `error`. |
| Chat widget | `templates/assistant/_layout.html` and `static/assistant/`, included by core's base layout for signed-in users. |
| Question log | `assistant.QuestionLog` (actor, channel, question, intent, status, latency), read-only in admin. |
| External chat token | `GET /api/assistant/directline-token`, only with `--assistant-external`. Returns `{token, expires_in, conversationId}`. 503 JSON when no secret is set. |

Intents are search, path (upstream), impact (downstream), relationship (shared upstream of two nodes) and change_log. Codes resolve in order: exact node ID, exact code in any zone, then prefix. A prefix that stops at a separator wins (`ABC-1` finds `ABC-1-X`, not `ABC-10`). A code found in several zones comes back as candidates. A zone named in the question narrows them.

## Asking questions

- Category labels from `domain.yaml` (both `en` and `zh-TW`) are recognised automatically; `assistant.synonyms` only adds extra words. Avoid one-character synonyms, which match inside other words.
- When the ID template contains `{zone}`, the same code exists in several zones and a bare code comes back `ambiguous` with candidates. Name the zone or the full ID: 「Z1 的 PUM001 停機會影響哪些苗床？」 or `what breaks if Z1-pump-PUM001 fails?`.
- An impact answer lists every downstream node with counts per category. It is not filtered to the category named in the question.

## Three read-only layers

1. **Database account.** The `assistant_ro` alias logs in as a SELECT-only account. The database itself refuses INSERT, UPDATE, DELETE and CREATE from it (MySQL errno 1142, PostgreSQL SQLSTATE 42501).
2. **Scoped router.** Inside `assistant.readonly.readonly_scope()`, reads of the platform's data apps go to `assistant_ro` and any ORM write to them raises `ReadOnlyViolation`. Sessions, auth, the cache table and the assistant's own log stay on the default connection, so the request can still save them.
3. **Refusal first.** The parser checks write words (create, delete, import, 新增, 刪除, 匯入 ...) before anything else. A write question gets `status: refused` with no database query.

## Rules when extending

- Add keywords to the tables in `assistant/lexicon.py`, never as branches in code. Matching is leftmost-longest, so a read phrase that contains a write word ("change log", "變更紀錄") must be listed in full to stay a read.
- Category words come from `domain.yaml`: each category's key, both labels, and `assistant.synonyms`. A category word that equals a keyword wins.
- Codes are found by splitting the text into tokens and then filtering them. CJK characters always split a token, so a code is never glued to the Chinese text around it. Codes written in CJK characters are not extracted.
- Read through `core.graph.get_graph()` and core querysets inside `readonly_scope()`. Never open a raw cursor on the default connection, because that bypasses all three layers.
- Any list you cap must return `truncated` and the full `total`. Upstream paths are capped and folded into one tree at the asked node.
- Write the question log after the scope ends.

After a change, run `python manage.py test verify` on both databases (the `gradatim-verify` skill). The `test_*_assistant.py` tests check the database refusal by raw SQL on `assistant_ro`, the router scope, the refusal path, the bilingual intent tables, answers against the networkx oracle, and HTTP auth.

---

## 中文摘要

`assistant` 模組以規則解析中英文問題，不呼叫任何模型或外部網路。它只讀不寫，有三層防護。第一層是唯讀資料庫帳號，資料庫本身就會拒絕寫入。第二層是 `readonly_scope()` 內的路由器，任何 ORM 寫入都會丟出例外，但 session、登入與助理自己的紀錄仍走預設連線。第三層是先拒絕含寫入意圖的問題，完全不查詢資料庫。產生專案時加上 `--modules core,assistant`，設定 `ASSISTANT_DB_USER` 與 `ASSISTANT_DB_PASSWORD` 後執行 `python manage.py setup_readonly_role`（可重複執行）。加上 `--assistant-external` 會多開 Direct Line 權杖端點，密鑰只留在伺服器端。關鍵字請加在 `assistant/lexicon.py`。若 ID 規則含 `{zone}`，同一代號會出現在多個地區，提問時要指明地區或完整 ID（例如「Z1 的 PUM001 停機會影響哪些苗床？」），否則會回傳候選清單；影響範圍會列出全部下游並依類別計數，不會只篩出問題提到的類別。修改後須在兩種資料庫上執行 `python manage.py test verify`。
