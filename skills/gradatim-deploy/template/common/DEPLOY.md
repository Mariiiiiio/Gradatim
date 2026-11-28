# Deploying this Gradatim project

Every setting comes from the environment. `.env.example` lists each one with a safe placeholder. Copy it to `.env`, replace every `change-me` value, and never commit `.env` (`.gitignore` and `.dockerignore` both exclude it).

## Docker Compose

```
cp .env.example .env
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

| Service | Role |
|---|---|
| `db` | MySQL 8.0 (utf8mb4, `STRICT_TRANS_TABLES`) or PostgreSQL 16, with a healthcheck and the `db-data` volume |
| `setup` | One-shot. Waits for the database, then `migrate`, `createcachetable`, and `setup_readonly_role` when the assistant is installed. Every step converges, so it runs on every `up`. Web and worker start only after it exits 0 |
| `web` | `collectstatic`, then gunicorn on port 8000 (published as `WEB_PORT`) |
| `worker` | `run_worker`, only when the ingest module is installed. Shares the `ingest-data` volume with `web` |
| `redis` | Optional, under the `redis` profile |

Import a sheet from the shell with `docker compose exec web python manage.py import_sheet /data/ingest/FILE.xlsx` (copy the file in with `docker compose cp FILE.xlsx web:/data/ingest/`). After a code or `domain.yaml` change, run `docker compose up -d --build` again. Tear a trial stack down with `docker compose down -v`, which also deletes its volumes.

To use Redis as the shared cache, set `CACHE_URL=redis://redis:6379/0` in `.env` and start with `docker compose --profile redis up -d`.

## Local (your own database)

Create the database on your MySQL 8 or PostgreSQL 16 server, set the `DB_*` values in `.env`, then run `./run_local.sh` (macOS, Linux) or `powershell -ExecutionPolicy Bypass -File run_local.ps1` (Windows). The script creates `.venv`, installs requirements, checks the database connection and names the settings to fix when it fails, applies the same steps as the `setup` service plus `collectstatic`, then runs the dev server and, with ingest, the worker. Ctrl-C stops both. A variable already set in the shell wins over `.env`.

`runserver` is for trials. For production, serve `gradatim.wsgi:application` with gunicorn (or any WSGI server), run `python tools/prepare.py` before each start, and keep one `python manage.py run_worker` running when ingest is installed.

## Production checklist

- [ ] `DEBUG=0`. It is the default; startup refuses DEBUG off without a key.
- [ ] `SECRET_KEY` set to a long random value that lives only in the environment.
- [ ] `ALLOWED_HOSTS` lists the public host names.
- [ ] `CSRF_TRUSTED_ORIGINS` lists the public origins with scheme (`https://graph.example.com`) when a proxy terminates TLS.
- [ ] `SECURE_COOKIES=1` once users reach the site over HTTPS. It defaults to 0 so plain-HTTP trials can log in.
- [ ] The shared cache is not process-local. `CACHE_URL` is `db` (default) or `redis://...`, never `locmem` with more than one gunicorn worker or a separate worker. `python manage.py check` warns (`core.W001`) otherwise.
- [ ] With ingest, a worker is running (`docker compose ps worker`, or your process manager), and web and worker share `GRADATIM_INGEST_DIR`.
- [ ] Backups of the database are scheduled and a restore has been tried. With Compose:
  `docker compose exec db sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction "$MYSQL_DATABASE"' > backup.sql`
  or `docker compose exec db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > backup.sql`.
- [ ] Back up `GRADATIM_INGEST_DIR` too if you keep uploaded and exported files.

## Ingest file retention

Uploaded sheets and exported workbooks under `GRADATIM_INGEST_DIR` (the `ingest-data` volume in Compose) are never deleted by the application. They are the evidence behind each job. Prune them on your own schedule, for example files older than 90 days, and only for jobs that have finished.

## Assistant read-only account, least privilege

The assistant reads through `ASSISTANT_DB_USER`, a SELECT-only account that `setup_readonly_role` creates or updates on every start. Creating accounts needs an admin connection.

- In Compose on PostgreSQL, the app account is the superuser the `postgres` image creates from `DB_USER`. That is fine for a demo, not for production.
- In Compose on MySQL, only the one-shot `setup` service connects as root (`DB_ROOT_PASSWORD`), and only when the assistant is installed. Web and worker use `DB_USER`, which has rights on its own database only.

For production, keep the app account free of admin rights:

1. As an admin, once: run `python manage.py setup_readonly_role` with `DB_USER` and `DB_PASSWORD` set to the admin account, and the same `ASSISTANT_DB_USER` and `ASSISTANT_DB_PASSWORD` as the app. Rerun it after every upgrade whose migrations add tables, so the account can read them.
2. Give the app account only what Django needs on its own database: on MySQL `SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES, DROP` on `db.*`; on PostgreSQL ownership of the database or schema, without `SUPERUSER` or `CREATEROLE`.
3. Set `ASSISTANT_SETUP_ROLE=0` for the app, so startup skips the step it no longer has the rights for.
