"""Write the deploy files of a generated Gradatim project. Called by gradatim-build's generate.py.

Files under template/common go to every project, template/<mode> only to that deploy mode. A file
ending in .tmpl is rendered with string.Template (delimiter @@, because Compose and Actions use $)
and lands without the suffix. Everything else is copied byte for byte.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Callable

TEMPLATE = Path(__file__).resolve().parents[1] / "template"
MODES = ("docker", "local")
SKIP_NAMES = {"__pycache__", ".DS_Store"}
EXECUTABLE_SUFFIXES = {".sh"}


class Slots(Template):
    delimiter = "@@"


@dataclass(frozen=True)
class Target:
    db: str
    modules: tuple[str, ...]
    mode: str
    assistant_external: bool

    @property
    def ingest(self) -> bool:
        return "ingest" in self.modules

    @property
    def assistant(self) -> bool:
        return "assistant" in self.modules


@dataclass(frozen=True)
class Db:
    port: int
    compose_service: str
    ci_service: str
    ci_user: str
    # Inside Compose, the account the one-shot setup service uses to create the assistant's read-only role.
    # None means the app account can (the postgres image makes DB_USER a superuser).
    compose_admin: tuple[str, str] | None


DATABASES = {
    "mysql": Db(
        port=3306,
        compose_service="""\
  db:
    image: mysql:8.0
    command: ["--character-set-server=utf8mb4", "--collation-server=utf8mb4_unicode_ci", "--sql-mode=STRICT_TRANS_TABLES"]
    environment:
      MYSQL_DATABASE: ${DB_NAME:-gradatim}
      MYSQL_USER: ${DB_USER:-gradatim}
      MYSQL_PASSWORD: ${DB_PASSWORD:?set DB_PASSWORD in .env}
      MYSQL_ROOT_PASSWORD: ${DB_ROOT_PASSWORD:?set DB_ROOT_PASSWORD in .env}
    volumes:
      - db-data:/var/lib/mysql
    healthcheck:
      # TCP on purpose: the image's first-boot init server listens on the socket only.
      test: ["CMD-SHELL", "mysqladmin ping -h 127.0.0.1 -uroot -p\\"$$MYSQL_ROOT_PASSWORD\\" --silent"]
      interval: 5s
      timeout: 5s
      retries: 30
      start_period: 30s
    restart: unless-stopped
""",
        ci_service="""\
      db:
        image: mysql:8.0
        env:
          MYSQL_ROOT_PASSWORD: ci-only
          MYSQL_DATABASE: gradatim
        ports:
          - 3306:3306
        options: >-
          --health-cmd "mysqladmin ping -h 127.0.0.1 -uroot -pci-only --silent"
          --health-interval 5s --health-timeout 5s --health-retries 30
""",
        ci_user="root",
        compose_admin=("root", "${DB_ROOT_PASSWORD:?set DB_ROOT_PASSWORD in .env}"),
    ),
    "postgresql": Db(
        port=5432,
        compose_service="""\
  db:
    image: postgres:16
    environment:
      POSTGRES_DB: ${DB_NAME:-gradatim}
      POSTGRES_USER: ${DB_USER:-gradatim}
      POSTGRES_PASSWORD: ${DB_PASSWORD:?set DB_PASSWORD in .env}
    volumes:
      - db-data:/var/lib/postgresql/data
    healthcheck:
      # TCP on purpose: the image's first-boot init server listens on the socket only.
      test: ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U \\"$$POSTGRES_USER\\" -d \\"$$POSTGRES_DB\\""]
      interval: 5s
      timeout: 5s
      retries: 30
      start_period: 10s
    restart: unless-stopped
""",
        ci_service="""\
      db:
        image: postgres:16
        env:
          POSTGRES_PASSWORD: ci-only
          POSTGRES_DB: gradatim
        ports:
          - 5432:5432
        options: >-
          --health-cmd "pg_isready -h 127.0.0.1 -U postgres"
          --health-interval 5s --health-timeout 5s --health-retries 30
""",
        ci_user="postgres",
        compose_admin=None,
    ),
}

WORKER_SERVICE = """\
  worker:
    <<: *app
    command: ["worker"]
    depends_on:
      setup:
        condition: service_completed_successfully

"""


def always(t: Target) -> bool:
    return True


@dataclass(frozen=True)
class Var:
    name: str
    value: str
    note: str
    when: Callable[[Target], bool] = always
    optional: bool = False
    compose_sets: bool = False


def _docker(t):
    return t.mode == "docker"


def _local(t):
    return t.mode == "local"


def _db_port(t):
    return str(DATABASES[t.db].port)


ENV_SECTIONS = [
    ("Django", [
        Var("SECRET_KEY", "change-me-to-a-long-random-string",
            "Required while DEBUG is off. Make one with: python -c \"import secrets; print(secrets.token_urlsafe(50))\""),
        Var("DEBUG", "0", "Keep 0 outside development."),
        Var("ALLOWED_HOSTS", "localhost,127.0.0.1", "Comma-separated host names this site answers to."),
        Var("CSRF_TRUSTED_ORIGINS", "", "Comma-separated origins with scheme, e.g. https://graph.example.com, when served behind a proxy."),
        Var("SECURE_COOKIES", "0", "Set 1 when users reach the site over HTTPS; session and CSRF cookies become Secure."),
        Var("SESSION_COOKIE_AGE", "28800", "Idle seconds before a session expires (sliding).", optional=True),
        Var("GRADATIM_DOMAIN", "/path/to/domain.yaml", "Defaults to domain.yaml next to manage.py.", optional=True),
        Var("LANGUAGE_CODE", "en", "", optional=True),
        Var("TIME_ZONE", "UTC", "", optional=True),
        Var("LOG_LEVEL", "INFO", "", optional=True),
    ]),
    ("Database", [
        Var("DB_ENGINE", "@db", "mysql or postgresql. Defaults to the engine the project was generated for.",
            compose_sets=True),
        Var("DB_HOST", "127.0.0.1", "", compose_sets=True),
        Var("DB_PORT", "@port", "", compose_sets=True),
        Var("DB_NAME", "gradatim", "The db container creates it; in local mode it must already exist on your server."),
        Var("DB_USER", "gradatim", ""),
        Var("DB_PASSWORD", "change-me", ""),
        Var("DB_ROOT_PASSWORD", "change-me-root",
            "Root password of the MySQL container; the setup service also uses it to create the assistant's account.",
            when=lambda t: _docker(t) and t.db == "mysql"),
        Var("DB_CONN_MAX_AGE", "60", "Seconds a database connection is reused.", optional=True),
        Var("DB_WAIT_SECONDS", "60", "How long startup waits for the database before giving up with a message.",
            optional=True),
    ]),
    ("Shared cache (holds only the graph version number)", [
        Var("CACHE_URL", "db",
            "db (default), or redis://redis:6379/0 with `docker compose --profile redis up -d`. "
            "Never locmem with more than one process.",
            when=_docker),
        Var("CACHE_URL", "db", "db (default) or redis://host:6379/0. Never locmem with more than one process.",
            when=_local),
        Var("CACHE_BACKEND", "db", "Older name for CACHE_URL; used only when CACHE_URL is unset.", optional=True),
    ]),
    ("Web server", [
        Var("WEB_PORT", "8000", "Host port the web container is published on.", when=_docker),
        Var("GUNICORN_WORKERS", "3", "Gunicorn worker processes.", when=_docker),
        Var("RUNSERVER_ADDR", "127.0.0.1:8000", "Address run_local serves on.", when=_local),
    ]),
    ("Ingest", [
        Var("GRADATIM_INGEST_DIR", "/data/ingest",
            "Uploads and exports. Web and worker must see the same directory. Files are never deleted.",
            compose_sets=True, when=lambda t: t.ingest and _docker(t)),
        Var("GRADATIM_INGEST_DIR", "var/ingest",
            "Uploads and exports. Web and worker must see the same directory. Files are never deleted.",
            optional=True, when=lambda t: t.ingest and _local(t)),
        Var("GRADATIM_INGEST_INLINE", "1", "With DEBUG on, 1 runs a submitted job inside the web process.",
            optional=True, when=lambda t: t.ingest),
        Var("GRADATIM_MAX_UPLOAD_MB", "25", "", optional=True, when=lambda t: t.ingest),
        Var("GRADATIM_EXPORT_MAX_ROWS", "200000", "", optional=True, when=lambda t: t.ingest),
        Var("GRADATIM_JOB_HEARTBEAT_SECONDS", "5", "", optional=True, when=lambda t: t.ingest),
        Var("GRADATIM_JOB_STALE_SECONDS", "120", "A job silent this long is requeued.", optional=True,
            when=lambda t: t.ingest),
        Var("GRADATIM_JOB_MAX_ATTEMPTS", "3", "", optional=True, when=lambda t: t.ingest),
    ]),
    ("Assistant", [
        Var("ASSISTANT_DB_USER", "gradatim_ro", "SELECT-only account the assistant reads through. Must differ from DB_USER.",
            when=lambda t: t.assistant),
        Var("ASSISTANT_DB_PASSWORD", "change-me-ro", "", when=lambda t: t.assistant),
        Var("ASSISTANT_SETUP_ROLE", "1",
            "1 runs setup_readonly_role at every start (needs a DB_USER that may create accounts). "
            "0 when a DBA manages the account.", optional=True, when=lambda t: t.assistant),
        Var("ASSISTANT_API_KEY", "", "Lets X-Api-Key callers use /api/assistant/ask. Empty means no key works.",
            when=lambda t: t.assistant),
        Var("DIRECTLINE_SECRET", "", "External chat track. Stays on the server.", when=lambda t: t.assistant_external),
        Var("DIRECTLINE_TOKEN_URL", "https://directline.botframework.com/v3/directline/tokens/generate", "",
            optional=True, when=lambda t: t.assistant_external),
    ]),
]


def env_example(t: Target) -> str:
    out = [
        "# Copy to .env and replace every change-me value. Never commit .env.",
        "# Lines starting with # are defaults you can uncomment.",
    ]
    if t.mode == "docker":
        out.append("# Values marked 'set by docker-compose.yml' are fixed there and ignored here.")
    for title, variables in ENV_SECTIONS:
        lines = []
        for v in variables:
            if not v.when(t):
                continue
            value = {"@db": t.db, "@port": _db_port(t)}.get(v.value, v.value)
            note = v.note
            fixed = t.mode == "docker" and v.compose_sets
            if fixed:
                note = "set by docker-compose.yml"
                value = {"DB_HOST": "db"}.get(v.name, value)
            if note:
                lines.append(f"# {v.name}: {note}")
            lines.append(f"# {v.name}={value}" if v.optional or fixed else f"{v.name}={value}")
        if lines:
            out += ["", f"# {title}", *lines]
    return "\n".join(out) + "\n"


def slots(t: Target) -> dict[str, str]:
    db = DATABASES[t.db]
    setup_env = ""
    if t.assistant and db.compose_admin:
        user, password = db.compose_admin
        setup_env = f"""\
    environment:
      <<: *app-env
      DB_USER: {user}
      DB_PASSWORD: {password}
"""
    ci_env = ""
    ci_steps = ""
    if t.assistant:
        ci_env = "      ASSISTANT_DB_USER: gradatim_ro\n      ASSISTANT_DB_PASSWORD: ci-only-ro\n"
        ci_steps = "      - run: python manage.py setup_readonly_role\n"
    return {
        "db": t.db,
        "db_port": str(db.port),
        "db_service": db.compose_service,
        "setup_env": setup_env,
        "worker_service": WORKER_SERVICE if t.ingest else "",
        "ci_service": db.ci_service,
        "ci_user": db.ci_user,
        "ci_env": ci_env,
        "ci_steps": ci_steps,
    }


def _files(root: Path):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if p.is_file() and not SKIP_NAMES & set(rel.parts):
            yield rel


def render(out: Path, t: Target, requirements: set[str]) -> list[Path]:
    """Write the deploy files for `t` into `out`, add their pip requirements to `requirements`, return paths written."""
    if t.mode not in MODES:
        raise ValueError(f"deploy mode must be one of {MODES}, got {t.mode!r}")
    values = slots(t)
    written = []
    for part in ("common", t.mode):
        src = TEMPLATE / part
        for rel in _files(src):
            if rel == Path("requirements.txt"):
                requirements.update(x.strip() for x in (src / rel).read_text().splitlines() if x.strip())
                continue
            target = out / (rel.with_suffix("") if rel.suffix == ".tmpl" else rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            if rel.suffix == ".tmpl":
                target.write_text(Slots((src / rel).read_text()).substitute(values))
            else:
                shutil.copyfile(src / rel, target)
            if target.suffix in EXECUTABLE_SUFFIXES:
                os.chmod(target, 0o755)
            written.append(target.relative_to(out))
    env = out / ".env.example"
    env.write_text(env_example(t))
    written.append(env.relative_to(out))
    return written
