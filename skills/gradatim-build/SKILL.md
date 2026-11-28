---
name: gradatim-build
description: "Generate a runnable Gradatim dependency-graph platform (Django, MySQL or PostgreSQL) from a validated domain.yaml, choosing modules (core, ingest, assistant) and a deploy style. Use after the domain.yaml validates, or when asked to create, regenerate or add a module to a Gradatim project. 依 domain.yaml 產生可執行的 Gradatim 依賴圖平台（Django，MySQL 或 PostgreSQL），可選模組與部署方式。"
---

# Gradatim build

The generator copies static, tested code and the user's `domain.yaml`. Domain specifics are read at runtime, so there is no template rendering to review.

## Steps

1. Validate the domain first with the `gradatim-domain` skill. The generator refuses an invalid file and prints the same error.
2. Ask which database the user runs (`mysql` 8 or `postgresql` 16) and which optional modules they want.
3. Generate (needs `pip install pyyaml jsonschema`):
   ```
   python scripts/generate.py --domain path/to/domain.yaml --out ./my-graph --db postgresql --modules core
   ```
   `--modules` takes `core,ingest,assistant`; `core` is always included. `--assistant-external` lets the assistant call an external model API; the default is closed network. `--force` replaces a previously generated tree (it keeps `.git` and `.env`) and gives byte-identical output for the same inputs.
4. Follow the printed next steps: install requirements, set the `DB_*` and `SECRET_KEY` variables, `migrate`, `createcachetable`, `createsuperuser`.
5. Prove it with the `gradatim-verify` skill: `python manage.py test verify` against the real database. Do not report the project as working before that passes.

## What lands in the project

| Path | Source |
|---|---|
| `manage.py`, `gradatim/`, `core/` | `skills/gradatim-core/template` |
| `core/domain.py`, `core/domain.schema.json` | `skills/gradatim-domain`, copied verbatim |
| `ingest/`, `assistant/` | `skills/gradatim-<module>/template`, only when selected |
| `verify/` | `skills/gradatim-verify/template/verify`; a file named `test_*_<module>.py` is copied only when `<module>` is selected |
| `tools/synth.py` | the oracle, `skills/gradatim-verify/scripts/synth.py` |
| `gradatim/modules.py` | written: `MODULES`, `ASSISTANT_EXTERNAL`, `DB_ENGINE_DEFAULT` |
| `requirements.txt` | merged from every selected template's `requirements.txt` |

## Runtime settings (environment)

`DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `SECRET_KEY`, `DEBUG` (default off), `ALLOWED_HOSTS`, `CACHE_URL` (`redis://...` or `db`, default `db`), `GRADATIM_DOMAIN` (default `domain.yaml` next to `manage.py`). Startup refuses DEBUG off without `SECRET_KEY`, and `manage.py check` warns when the cache is process-local with DEBUG off.

---

## 中文摘要

先用 `gradatim-domain` 驗證 domain.yaml，再執行 `python scripts/generate.py --domain domain.yaml --out ./my-graph --db postgresql`。產生器只複製經過測試的靜態程式碼與 domain.yaml，寫入 `gradatim/modules.py`；相同輸入產生完全相同的檔案。完成後務必以 `python manage.py test verify` 在真實資料庫上驗證。
