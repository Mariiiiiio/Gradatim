---
name: gradatim-build
description: "Generate a runnable Gradatim dependency-graph platform (Django, MySQL or PostgreSQL) from a validated domain.yaml, choosing modules (core, ingest, assistant) and a deploy style. Use after the domain.yaml validates, or when asked to create, regenerate or add a module to a Gradatim project. 依 domain.yaml 產生可執行的 Gradatim 依賴圖平台（Django，MySQL 或 PostgreSQL），可選模組與部署方式。"
---

# Gradatim build

The generator copies static, tested code and the user's `domain.yaml`. Domain specifics are read at runtime. The only rendered files are three deploy files that depend on the database and module choice (see `gradatim-deploy`).

## Steps

1. Validate the domain first with the `gradatim-domain` skill. The generator refuses an invalid file and prints the same error.
2. Ask which database the user runs (`mysql` 8 or `postgresql` 16), which optional modules they want, and whether they deploy with Docker or run on their own machine.
3. Generate (needs `pip install pyyaml jsonschema`):
   ```
   python scripts/generate.py --domain path/to/domain.yaml --out ./my-graph --db postgresql \
       --modules core,ingest,assistant --deploy docker
   ```
   | Flag | Meaning |
   |---|---|
   | `--modules` | `core,ingest,assistant`; `core` is always included |
   | `--assistant-external` | Needs `assistant`. Adds the external chat track: a Direct Line token endpoint for an outside bot (`DIRECTLINE_SECRET`). The default is closed network |
   | `--deploy` | `docker` (default) writes Compose, Dockerfile and entrypoint; `local` writes `run_local.sh` and `run_local.ps1`. Both write `.env.example`, `DEPLOY.md` and CI |
   | `--force` | Replaces a previously generated tree, keeping `.git`, `.env`, `.venv` and `var` (local ingest files). Same inputs give byte-identical output |
4. Follow the printed next steps. Docker: `cp .env.example .env`, replace the `change-me` values, `docker compose up -d --build`. Local: point `DB_*` in `.env` at the user's database, then `./run_local.sh`. Both run `tools/prepare.py`, which waits for the database, then `migrate`, `createcachetable` and, with the assistant, `setup_readonly_role`. That command creates the SELECT-only `ASSISTANT_DB_USER` account and needs a `DB_USER` that may create accounts; set `ASSISTANT_SETUP_ROLE=0` when a DBA manages it. Then `createsuperuser`; non-interactively: `DJANGO_SUPERUSER_USERNAME=admin DJANGO_SUPERUSER_EMAIL=admin@example.com DJANGO_SUPERUSER_PASSWORD=... python manage.py createsuperuser --noinput`. `run_local.sh` loads `.env` itself; a bare `python manage.py ...` does not, so load it first with `set -a; . ./.env; set +a`. The web port is `WEB_PORT` (Docker) or the dev server's default 8000 (local).
5. Prove it with the `gradatim-verify` skill: `python manage.py test verify` against the real database. Do not report the project as working before that passes. A failing shipped test is a bug in these skills: report it with the domain that triggers it instead of patching the generated copy.

## What lands in the project

| Path | Source |
|---|---|
| `manage.py`, `gradatim/`, `core/` | `skills/gradatim-core/template` |
| `core/domain.py`, `core/domain.schema.json` | `skills/gradatim-domain`, copied verbatim |
| `ingest/`, `assistant/` | `skills/gradatim-<module>/template`, only when selected |
| `verify/` | `skills/gradatim-verify/template/verify`; a file named `test_*_<module>.py` is copied only when `<module>` is selected |
| `tools/synth.py` | the oracle, `skills/gradatim-verify/scripts/synth.py` |
| `gradatim/modules.py` | written: `MODULES`, `ASSISTANT_EXTERNAL`, `DB_ENGINE_DEFAULT` |
| `requirements.txt` | merged from every selected template's `requirements.txt` (Docker adds gunicorn) |
| `docker-compose.yml`, `Dockerfile`, `docker/`, or `run_local.sh`, `run_local.ps1` | `skills/gradatim-deploy/template/<mode>` |
| `.env.example`, `DEPLOY.md`, `.gitignore`, `tools/prepare.py`, `.github/workflows/ci.yml` | `skills/gradatim-deploy/template/common` and `scripts/render.py` |

## Runtime settings (environment)

`DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `SECRET_KEY`, `DEBUG` (default off), `ALLOWED_HOSTS`, `CACHE_URL` (`redis://...` or `db`, default `db`), `GRADATIM_DOMAIN` (default `domain.yaml` next to `manage.py`). With the assistant: `ASSISTANT_DB_USER`, `ASSISTANT_DB_PASSWORD`. The generated `.env.example` lists every variable for the chosen modules. Startup refuses DEBUG off without `SECRET_KEY`, and `manage.py check` warns when the cache is process-local with DEBUG off.

---

## 中文摘要

先用 `gradatim-domain` 驗證 domain.yaml，再執行 `python scripts/generate.py --domain domain.yaml --out ./my-graph --db postgresql --modules core,ingest,assistant --deploy docker`。`--assistant-external` 加開外部對話通道（需 assistant 模組）；`--deploy local` 改產生本機執行腳本。產生器只複製經過測試的靜態程式碼與 domain.yaml，寫入 `gradatim/modules.py`，並依資料庫與模組產生三個部署檔；相同輸入產生完全相同的檔案。有助理模組時，啟動會執行 `setup_readonly_role` 建立唯讀帳號，需具建立帳號權限的 `DB_USER`。完成後務必以 `python manage.py test verify` 在真實資料庫上驗證。
