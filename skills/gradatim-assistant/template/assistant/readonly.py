"""Read-only scope: inside `readonly_scope()`, domain-data reads use the SELECT-only alias and ORM writes raise.

Only the platform's own data apps are guarded. Sessions, auth, the cache table and the assistant's
own log always use the default connection, because the request still writes them.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from django.conf import settings

from assistant.conf import READONLY_ALIAS

_active: ContextVar[bool] = ContextVar("assistant_readonly", default=False)


class ReadOnlyViolation(RuntimeError):
    pass


@contextmanager
def readonly_scope():
    token = _active.set(True)
    try:
        yield
    finally:
        _active.reset(token)


def _guarded(model) -> bool:
    label = model._meta.app_label
    return label != "assistant" and label in settings.GRADATIM_MODULES


class ReadOnlyRouter:
    def db_for_read(self, model, **hints):
        if _active.get() and _guarded(model):
            return READONLY_ALIAS
        return None

    def db_for_write(self, model, **hints):
        if _active.get() and _guarded(model):
            raise ReadOnlyViolation(f"write to {model._meta.label} inside the assistant's read-only scope")
        return None

    def allow_migrate(self, db, app_label, **hints):
        if db == READONLY_ALIAS:
            return False
        return None
