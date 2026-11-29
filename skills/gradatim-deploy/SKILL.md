---
name: gradatim-deploy
description: "Deploy or run a generated Gradatim project: Docker Compose (database, one-shot setup, gunicorn web, ingest worker, optional Redis) or a local run against the user's own MySQL or PostgreSQL, plus the project's GitHub Actions CI and the production checklist. Use when a user wants to start, ship, containerize or CI-test their Gradatim project, fill in .env, or asks why startup cannot reach the database. 部署或執行 Gradatim 專案：Docker Compose（資料庫、一次性初始化、gunicorn 網站、匯入 worker、可選 Redis），或在本機連使用者自己的 MySQL／PostgreSQL 執行，並附專案的 GitHub Actions CI 與上線檢查清單；要啟動、上線、容器化、設定 .env 或排查無法連線資料庫時使用。"
---

# Gradatim deploy

The generator writes these files from `template/`; `scripts/render.py` decides which. `--deploy docker` (default) writes the Compose stack, `--deploy local` the run scripts. Both get `.env.example`, `DEPLOY.md`, `.gitignore`, `tools/prepare.py` and `.github/workflows/ci.yml`. Only `docker-compose.yml`, `ci.yml` and `.env.example` depend on the database and module choice; the rest is copied as is.

```
python ../gradatim-build/scripts/generate.py --domain domain.yaml --out ./my-graph --db postgresql \
    --modules core,ingest,assistant --deploy docker
```

## Docker Compose

```
cp .env.example .env            # replace every change-me value
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

| Service | What it does |
|---|---|
| `db` | `mysql:8.0` (utf8mb4, `STRICT_TRANS_TABLES`) or `postgres:16`. Healthcheck over TCP, `db-data` volume |
| `setup` | One-shot `tools/prepare.py`: wait for the database, `migrate`, `createcachetable`, `setup_readonly_role` with the assistant. Converges, so it runs on every `up`. Web and worker wait for it to exit 0 |
| `web` | `collectstatic`, then gunicorn on 8000. Healthcheck `docker/healthcheck.py` |
| `worker` | `run_worker`, only with ingest. Shares the `ingest-data` volume (`GRADATIM_INGEST_DIR=/data/ingest`) with web |
| `redis` | `--profile redis`, then `CACHE_URL=redis://redis:6379/0` |

The image runs as a non-root user, its code is read-only to that user, and `.dockerignore` keeps `.env` out of it. Use a distinct project name per stack (`docker compose -p NAME`) and tear trials down with `docker compose down -v`.

## Local

Create the database on your own server, set `DB_*` in `.env`, then `./run_local.sh` (macOS, Linux) or `powershell -ExecutionPolicy Bypass -File run_local.ps1` (Windows) (`run_local.ps1` has not been executed yet; treat it as untested). The script makes `.venv`, installs requirements, runs `tools/prepare.py` (which names the settings to fix when the database is unreachable), then the dev server and, with ingest, the worker. Ctrl-C stops both. Shell variables win over `.env`.

## Settings

`.env.example` documents every variable the project reads for the chosen modules, and `scripts/check_env.py PROJECT` fails when one is missing. The main ones:

| Variable | Meaning |
|---|---|
| `SECRET_KEY`, `DEBUG` | Startup refuses DEBUG off (the default) without a key |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | Public host names; origins with scheme behind a TLS proxy |
| `SECURE_COOKIES` | 0 by default so plain-HTTP trials can log in; set 1 behind TLS |
| `DB_ENGINE`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Compose fixes engine, host and port |
| `DB_ROOT_PASSWORD` | Compose on MySQL only. The `setup` service uses root to create the assistant's account |
| `DB_WAIT_SECONDS` | How long `prepare.py` waits for the database (60, local script 10) |
| `CACHE_URL` | `db` (default) or `redis://...`. Holds only the graph version, never `locmem` with several processes |
| `WEB_PORT`, `GUNICORN_WORKERS` | Compose web server |
| `RUNSERVER_ADDR` | Local dev server address |
| `GRADATIM_INGEST_DIR` and `GRADATIM_JOB_*` | Ingest; see the `gradatim-ingest` skill |
| `ASSISTANT_DB_USER`, `ASSISTANT_DB_PASSWORD`, `ASSISTANT_SETUP_ROLE` | The assistant's SELECT-only account; `ASSISTANT_SETUP_ROLE=0` when a DBA manages it |

## CI

- The generated project's `.github/workflows/ci.yml` starts the chosen database as a service container, installs, then runs `check`, `migrate`, `createcachetable`, `setup_readonly_role` (with the assistant) and `test verify`.
- This repo's `.github/workflows/skills.yml` generates every example domain with every module on both databases and runs the generated tests, checks `.env.example` coverage, and smoke-tests one Compose stack (`/login/` must return 200, then `down -v`).
- Lint both with `actionlint`.

## Guardrails

| Guardrail | How |
|---|---|
| Migrations never race | Only the one-shot `setup` service migrates; web and worker start after it succeeds |
| Startup converges on every start | Every `prepare.py` step is idempotent; a second `up` reports "No migrations to apply" and re-asserts the read-only role |
| No secret in the image | Compose reads `.env` at run time; `.dockerignore` excludes it; `${VAR:?}` stops `up` with a message when a secret is missing |
| A false-healthy database is not trusted | Both healthchecks use TCP, which the images' first-boot init servers do not listen on |
| Web and worker see the same files | One named volume mounted at `GRADATIM_INGEST_DIR` in both |
| No undocumented setting | `check_env.py` in the repo CI |

Production steps (DEBUG, keys, hosts, cookies, cache, worker, backups, ingest file retention, least-privilege accounts) are in the generated `DEPLOY.md`.

---

## 中文摘要

`--deploy docker`（預設）產生 Docker Compose：`db`（MySQL 8.0 或 PostgreSQL 16，含健康檢查與資料卷）、一次性的 `setup`（等待資料庫、migrate、建立快取表、有助理模組時建立唯讀帳號，每次啟動都可重複執行）、gunicorn `web`、有匯入模組時的 `worker`（與 web 共用 `ingest-data` 資料卷），以及以 `--profile redis` 啟用的 Redis。密鑰只放在 `.env`，不會進入映像檔。`--deploy local` 產生 `run_local.sh` 與 `run_local.ps1`（`run_local.ps1` 尚未實際執行驗證），連使用者自己的資料庫，無法連線時會指出該檢查哪些設定。兩種模式都有 `.env.example`（列出所有變數）、`DEPLOY.md`（上線檢查清單）與專案 CI。本 repo 的 `skills.yml` 對四個範例領域（其中一個使用中文欄位）× 兩種資料庫執行產生後的測試，並對一個 Compose 專案做 `/login/` 冒煙測試。
