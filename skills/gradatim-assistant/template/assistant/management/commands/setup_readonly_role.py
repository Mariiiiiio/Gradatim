"""Create or update the SELECT-only account behind the `assistant_ro` alias. Safe to rerun."""
import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connections
from django.db.backends.base.creation import TEST_DATABASE_PREFIX

from assistant.conf import READONLY_ALIAS

ACCOUNT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")


def mysql_statements(ops, user: str, password: str, databases: list[str]):
    account = "%s@'%%'"
    statements = [
        (f"CREATE USER IF NOT EXISTS {account} IDENTIFIED BY %s", [user, password]),
        (f"ALTER USER {account} IDENTIFIED BY %s", [user, password]),
    ]
    for db in databases:
        name = ops.quote_name(db)
        statements += [
            (f"REVOKE IF EXISTS ALL PRIVILEGES ON {name}.* FROM {account}", [user]),
            (f"REVOKE IF EXISTS GRANT OPTION ON {name}.* FROM {account}", [user]),
            (f"GRANT SELECT ON {name}.* TO {account}", [user]),
        ]
    return statements


def test_database_name(settings_dict) -> str | None:
    """The database `manage.py test` creates, unless this connection already is one."""
    name = settings_dict["NAME"]
    if name.startswith(TEST_DATABASE_PREFIX):
        return None
    return settings_dict.get("TEST", {}).get("NAME") or TEST_DATABASE_PREFIX + name


def postgresql_statements(cursor, ops, user: str, password: str, db: str):
    from psycopg import sql

    role = ops.quote_name(user)
    cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [user])
    create = [] if cursor.fetchone() else [(f"CREATE ROLE {role} LOGIN", None)]
    literal = sql.Literal(password).as_string(cursor.connection)
    return create + [
        (f"ALTER ROLE {role} WITH LOGIN PASSWORD {literal}", None),
        (f"GRANT CONNECT ON DATABASE {ops.quote_name(db)} TO {role}", None),
        (f"GRANT USAGE ON SCHEMA public TO {role}", None),
        (f"REVOKE CREATE ON SCHEMA public FROM {role}", None),
        (f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM {role}",
         None),
        (f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {role}", None),
        (f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO {role}", None),
    ]


class Command(BaseCommand):
    help = "Create or update the SELECT-only database account the assistant reads through (ASSISTANT_DB_USER)."

    def handle(self, **options):
        ro = settings.DATABASES[READONLY_ALIAS]
        default = connections["default"]
        user, password, db = ro["USER"], ro["PASSWORD"], default.settings_dict["NAME"]
        if not ACCOUNT.match(user):
            raise CommandError(f"ASSISTANT_DB_USER {user!r} must be 1-32 letters, digits or underscores")
        if user == default.settings_dict["USER"]:
            raise CommandError("ASSISTANT_DB_USER must differ from DB_USER; refusing to alter the main account")
        if not password:
            raise CommandError("set ASSISTANT_DB_PASSWORD first")
        if re.search(r"[`\"']", db):
            raise CommandError(f"unsupported database name {db!r}")

        with default.cursor() as c:
            if default.vendor == "mysql":
                # MySQL grants are kept by database name, so granting the test name now lets the test
                # runner's startup checks connect through this account before any test runs.
                test_db = test_database_name(default.settings_dict)
                statements = mysql_statements(default.ops, user, password, [db, *([test_db] if test_db else [])])
            elif default.vendor == "postgresql":
                statements = postgresql_statements(c, default.ops, user, password, db)
            else:
                raise CommandError(f"unsupported database vendor {default.vendor}")
            for stmt, params in statements:
                c.execute(stmt, params)

        self._probe(user, db)
        self.stdout.write(f"{user} can SELECT on {db} ({default.vendor}) and is refused writes")

    def _probe(self, user, db):
        from core.models import Node

        conn = connections[READONLY_ALIAS]
        table = conn.ops.quote_name(Node._meta.db_table)
        conn.close()
        try:
            with conn.cursor() as c:
                c.execute(f"SELECT COUNT(*) FROM {table}")
                c.fetchone()
        except DatabaseError as e:
            raise CommandError(f"{user} cannot read {db}: {e}. Has migrate run?") from None
        try:
            with conn.cursor() as c:
                c.execute(f"DELETE FROM {table} WHERE 1 = 0")
        except DatabaseError:
            return
        finally:
            conn.close()
        raise CommandError(f"{user} was allowed to DELETE on {db}; it has more than SELECT. Revoke its other grants.")
