---
name: gradatim-ingest
description: "Add, operate or extend spreadsheet import and export in a generated Gradatim project: cleaning messy .xlsx files, importing them through a database job queue with progress, cancel and per-row issues, and exporting the graph back to the same layout so a re-import rebuilds it exactly. Use when a user wants to load their data from Excel, export it, run or debug the import worker, or asks why a row was rejected. 為 Gradatim 專案加入或操作試算表匯入與匯出：清理雜亂的 .xlsx、經資料庫工作佇列匯入（含進度、取消與逐列問題回報），並以相同欄位格式匯出，重新匯入可完整還原圖；要從 Excel 載入資料、匯出、執行或除錯匯入 worker、或詢問某列為何被拒時使用。"
---

# Gradatim ingest

The `ingest` app turns the domain's spreadsheet layout into nodes and edges and back. Its code lives in `template/` and is copied as is. Every column, sheet and ID rule comes from `domain.yaml` through `core.registry.get_domain()`.

## Enable it

```
python ../gradatim-build/scripts/generate.py --domain domain.yaml --out ./my-graph --db postgresql --modules core,ingest
```

Then `migrate` as usual. Editors get an "Import / export" header link (`/ingest/`). Run one worker next to the web process:

```
python manage.py run_worker            # loop; --once drains the queue and exits (cron, schedulers)
```

With `DEBUG` on, the web process also runs a submitted job in a thread, so local trials need no worker. Set `GRADATIM_INGEST_INLINE=0` to turn that off.

| Need | Use |
|---|---|
| Import from the shell | `python manage.py import_sheet FILE [--dry-run] [--zone Z [--replace-zone]] [--audit full\|summary\|none]` |
| Export from the shell | `python manage.py export_sheet OUT.xlsx [--max-rows N]` |
| Upload, watch, cancel, issues CSV, download | `/ingest/` (editor role) |
| Clean a workbook in code | `ingest.cleaner.clean_file(path, domain)` returns rows plus structured issues, never prints |
| Rows to nodes and edges | `ingest.importer.plan_rows` (pure), then `ingest.importer.load` (writes through `core.services.bulk_load`) |
| Graph to rows | `ingest.exporter.sheet_rows` / `export_graph`, from the in-memory snapshot only |
| Queue operations | `ingest.jobs`: `submit_import`, `submit_export`, `claim`, `run_job`, `request_cancel`, `reap` |

Environment: `GRADATIM_INGEST_DIR` (uploads and exports; default `var/ingest` next to `manage.py`; web and worker must share it), `GRADATIM_MAX_UPLOAD_MB` (25), `GRADATIM_EXPORT_MAX_ROWS` (200000), `GRADATIM_JOB_HEARTBEAT_SECONDS` (5), `GRADATIM_JOB_STALE_SECONDS` (120), `GRADATIM_JOB_MAX_ATTEMPTS` (3).

## What import does with a sheet

1. Picks `sheet.sheet_name`, or the first sheet when none is set.
2. Unmerges merged ranges and fills every cell with the top-left value.
3. Treats empty, whitespace, `nan`, `NaN` and `None` as empty, and turns Excel's `50.0` into `50`.
4. Drops fully blank rows and summary rows (first filled cell starts with Total, Subtotal, 合計, 小計 and the like, and most of the row is empty). Each drop is counted, and each summary row is listed as a warning.
5. Matches headers ignoring case and spacing. Missing and unknown columns are reported by name. A missing zone column, or no path column at all, stops the import.
6. For each row, the filled path columns in order form a chain. Each code becomes `compose_id(code, zone, category)`, and consecutive members become edges. An attribute goes to the row's node of the attribute's category. A different value for the same node in a later row wins and is reported.

`import_sheet` runs the job in the calling process, so no worker is needed; uploads from the web page go through the queue and show live progress there. Export writes one row per root-to-sink path. A node that feeds several children appears in several rows, so an export usually has more rows than the sheet that was imported. That is expected, and re-importing it gives the identical graph.

## Invariants

- One write path. Import writes only through `core.services.bulk_load` and `remove_zone`. One import shares one `group_key`, so a `full`-audit import restores as one operation from the change log.
- One bad row is an issue, not a failed import. Rows load in chunks of 250. A chunk the services refuse is retried row by row, each row in its own savepoint. Cycles, hierarchy and category clashes come back as row issues with the sheet's row number.
- Append mode never clears what the sheet does not mention. Existing attributes merge with the sheet's, and node status is kept.
- Append commits per chunk, so a crash or cancel keeps finished chunks and a rerun converges. `replace_zone` and dry runs are one transaction, all or nothing.
- Export emits one row per root-to-sink path, in `domain.headers` order. Its report says `lossless` only when nothing was truncated, every path fits one row (one zone, columns in order) and every attribute landed in a column. A lossless export re-imports to the identical node set, edge set and attributes. Node status has no column and comes back active in an empty database.
- Job status changes only along `ingest.models.TRANSITIONS`, by compare-and-set. PENDING goes to CLEANING, IMPORTING, VALIDATING, DONE for imports, and EXPORTING, DONE for exports. FAILED and CANCELLED are terminal.

## Guardrails (each has a test in `verify/test_*_ingest.py`)

| Guardrail | How |
|---|---|
| Two workers never take one job | `claim` uses `select_for_update(skip_locked=True)` |
| A dead worker's job does not hang | Heartbeat every few seconds from its own thread and connection. `reap` requeues a silent job, and fails it after `GRADATIM_JOB_MAX_ATTEMPTS` |
| A reaped worker that wakes up cannot overwrite the new owner | Every status change matches on status and worker, and a miss stops the job (`Lost`) |
| Cancel works mid-run | The heartbeat thread reads `cancel_requested`, and the import stops at the next chunk or row |
| Health is visible | Integrity counts (cycles, orphans, hierarchy, unknown categories, roots per zone) are stored before and after each import |
| No silent caps | Job lists, issue tables and exports report totals and `truncated` |
| Correctness | The networkx oracle runs again on a `--messy` synthetic sheet through the real pipeline, then export, empty the database, re-import, compare |

## When extending

- Keep the cleaner and `plan_rows` pure. They take a workbook or rows and return rows and `Issue`s. Put new row checks there, each with a code and a row number.
- Add a job kind by adding its stages to `STAGES`, its edges to `TRANSITIONS` and a runner to `jobs.RUNNERS`. Do not branch on kind elsewhere.
- Never write `Node` or `Edge` from this app. Extend `core.services` instead, and keep the version bump on commit.

After a change, run `python manage.py test verify` on both databases (the `gradatim-verify` skill).

---

## 中文摘要

`import_sheet` 在當下的程序內執行，不需要 worker；從網頁上傳則走任務佇列並顯示進度。匯出是每條「根到末端」的路徑一列，同一節點供應多個下游時會出現在多列，所以匯出列數通常多於匯入列數，這是正常的，再匯入會得到完全相同的圖。

`ingest` 模組負責試算表與圖之間的轉換。匯入會先清理 .xlsx：解除合併儲存格並補值、把空白、`nan`、`None` 視為空值、`50.0` 轉成 `50`、移除空白列與合計列，並逐欄核對欄名。之後依路徑欄位的順序建立節點與邊，一律經 `core.services` 寫入。每 250 列為一批，被拒的批次改為逐列重試，所以單一壞列只會成為一筆問題（附列號），不會讓整份匯入失敗。匯出由記憶體快照產生，每條根到末端的路徑一列；報告顯示 `lossless` 時，重新匯入可得到完全相同的圖。工作佇列存在資料庫，以 `SKIP LOCKED` 認領，具心跳、逾時回收、取消與前後健康檢查。啟用方式是在產生器加上 `--modules core,ingest`，並執行 `python manage.py run_worker`。
