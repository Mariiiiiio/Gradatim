---
name: gradatim-verify
description: "Prove a generated Gradatim dependency-graph platform is correct: synthetic spreadsheet data plus networkx ground truth for upstream, downstream and shared-upstream answers, import-export round-trip, and the database-level read-only check for the assistant. Use after generating or changing a Gradatim project, or when asked whether its answers can be trusted. 驗證 Gradatim 產生的專案是否正確：合成資料與 networkx 標準答案、匯入匯出往返、查詢助理的資料庫唯讀檢查；產生或修改專案後使用。"
---

# Gradatim verification

The app is checked against answers it did not compute. Never accept "the tests pass" without running them against a real MySQL or PostgreSQL database.

## The oracle

`scripts/synth.py` (copied into every project as `tools/synth.py`) reads `domain.yaml` and writes:

- `dataset.xlsx`, one row per root-to-leaf path in the domain's sheet layout. `--messy` adds merged zone cells, blank rows and a total row, so the cleaning steps are exercised.
- `expected.json`, the graph and query answers computed with networkx. Nodes are `[category, code, zone]` triples. The oracle never calls the app's ID rule.

```
python tools/synth.py domain.yaml out/ --messy --seed 7
```

## The checks (the `verify` app in every generated project)

| Check | Proves |
|---|---|
| Core oracle | ancestors, descendants, shared upstream, roots and upstream path counts equal networkx exactly |
| Spreadsheet oracle (ingest) | the same, after the real cleaning and import pipeline |
| Round-trip (ingest) | import, export, re-import into an empty database gives the identical graph |
| Read-only (assistant) | raw SQL writes on the assistant's connection are refused by the database itself |

Run them:

```
python manage.py test verify
```

Run on every database the project supports. A pass on one engine says nothing about the other.

## Browser check

Django tests cannot run HTMX or Alpine. With the site running and data imported, check the tree and the assistant panel in a real browser:

```
pip install playwright && playwright install chromium
python scripts/ui_check.py http://127.0.0.1:8000 USERNAME PASSWORD
```

`UI_CHECK_BROWSER_CHANNEL=chrome` uses an installed Google Chrome instead. It expands three tree levels and asserts each stays open, and that the assistant panel stays hidden until its toggle is pressed.

## When a check fails

Trust the oracle first. It is small and independent. Fix the app, not the expectation. If `expected.json` itself looks wrong, rerun `synth.py` with the same seed and compare with networkx by hand before touching anything.

---

## 中文摘要

驗證以 `tools/synth.py` 產生的合成資料與 networkx 標準答案為準，App 自己算的結果必須與之完全一致。`python manage.py test verify` 涵蓋：核心查詢對照、試算表匯入後對照、匯入→匯出→再匯入往返、查詢助理連線被資料庫拒絕寫入。每一種支援的資料庫都要各跑一次；介面行為另以 `scripts/ui_check.py` 在真實瀏覽器中檢查樹狀圖展開與助理面板；測試失敗時先相信標準答案，修 App 而不是改答案。
