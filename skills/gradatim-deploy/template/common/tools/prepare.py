"""Bring the database and static files to a servable state. Every step converges, so run it on every start.

usage: python tools/prepare.py [--wait SECONDS] [--skip-static]

Waits for the database (DB_WAIT_SECONDS, default 60) and names the settings to fix when it stays
unreachable, then runs migrate, createcachetable (a no-op unless CACHE_URL is db),
setup_readonly_role when the assistant is installed and ASSISTANT_SETUP_ROLE is not 0, and collectstatic.
"""
import argparse
import os
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "gradatim.settings")


def describe(db: dict) -> str:
    engine = db["ENGINE"].rsplit(".", 1)[-1]
    return f"{engine} database {db['NAME']!r} at {db['HOST']}:{db['PORT']} as user {db['USER']!r}"


def wait_for_db(seconds: float) -> None:
    from django.db import OperationalError, connections

    conn = connections["default"]
    deadline = time.monotonic() + seconds
    while True:
        try:
            conn.ensure_connection()
            print(f"prepare: connected to the {describe(conn.settings_dict)}", flush=True)
            return
        except OperationalError as e:
            if time.monotonic() >= deadline:
                sys.exit(
                    f"prepare: cannot reach the {describe(conn.settings_dict)}: {e}\n"
                    "Check DB_ENGINE, DB_HOST, DB_PORT, DB_NAME, DB_USER and DB_PASSWORD (environment or .env), "
                    "that the server is running, and that the database exists."
                )
            conn.close()
            time.sleep(1)


def steps(skip_static: bool):
    from django.conf import settings

    yield "migrate", ["migrate", "--noinput"]
    yield "createcachetable", ["createcachetable"]
    if "assistant" in settings.GRADATIM_MODULES and os.environ.get("ASSISTANT_SETUP_ROLE", "1") != "0":
        yield "setup_readonly_role", ["setup_readonly_role"]
    if not skip_static:
        yield "collectstatic", ["collectstatic", "--noinput", "-v0"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--wait", type=float, default=float(os.environ.get("DB_WAIT_SECONDS", "60")))
    ap.add_argument("--skip-static", action="store_true", help="leave collectstatic to the web process")
    a = ap.parse_args(argv)

    import django
    from django.core.management import CommandError, call_command

    django.setup()
    wait_for_db(a.wait)
    for name, args in steps(a.skip_static):
        print(f"prepare: {name}", flush=True)
        try:
            call_command(*args)
        except CommandError as e:
            sys.exit(f"prepare: {name} failed: {e}")
    print("prepare: ready", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
