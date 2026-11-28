"""Gradatim domain model: load, validate and query a domain.yaml.

This file is the single implementation of the domain rules (category levels,
hierarchy check, node-ID composition, sheet column mapping). The generator
copies it verbatim into the generated project as `core/domain.py`.

CLI:  python domain.py path/to/domain.yaml
"""
from __future__ import annotations

import json
import re
import string
import sys
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import jsonschema
import yaml

SCHEMA_PATH = Path(__file__).with_name("domain.schema.json")
if not SCHEMA_PATH.exists():
    SCHEMA_PATH = Path(__file__).resolve().parent.parent / "domain.schema.json"

ID_FIELDS = {"code", "zone", "category"}
_ID_UNSAFE = re.compile(r"[^\w\-.]+", re.UNICODE)


class DomainError(ValueError):
    pass


@dataclass(frozen=True)
class Category:
    key: str
    label: dict
    level: int


@dataclass(frozen=True)
class PathColumn:
    column: str
    category: str


@dataclass(frozen=True)
class AttributeColumn:
    column: str
    key: str
    category: str


@dataclass(frozen=True)
class Domain:
    name: str
    title: dict
    categories: tuple[Category, ...]
    id_template: str
    sheet_name: str | None
    zone_column: str
    path: tuple[PathColumn, ...]
    attributes: tuple[AttributeColumn, ...]
    ignore_columns: tuple[str, ...]
    synonyms: dict

    @cached_property
    def by_key(self) -> dict[str, Category]:
        return {c.key: c for c in self.categories}

    @cached_property
    def headers(self) -> list[str]:
        """Canonical column order for export (and the set import accepts)."""
        return ([self.zone_column] + [p.column for p in self.path]
                + [a.column for a in self.attributes])

    def level(self, category: str) -> int:
        return self.by_key[category].level

    def can_feed(self, parent_category: str, child_category: str) -> bool:
        """Hierarchy rule: a child sits at the same level as its parent or deeper."""
        return self.level(child_category) >= self.level(parent_category)

    def compose_id(self, code: str, zone: str, category: str) -> str:
        """The only place a node ID is built. Import, forms and export all call this."""
        raw = self.id_template.format(code=code.strip(), zone=zone.strip(), category=category)
        return _ID_UNSAFE.sub("-", raw).strip("-")


def _check_semantics(d: Domain) -> None:
    keys = [c.key for c in d.categories]
    if len(set(keys)) != len(keys):
        raise DomainError(f"duplicate category keys: {keys}")
    fields = {f for _, f, _, _ in string.Formatter().parse(d.id_template) if f}
    if not fields <= ID_FIELDS:
        raise DomainError(f"id.template may only use {sorted(ID_FIELDS)}, got {sorted(fields)}")
    if "zone" not in fields:
        print("warning: id.template has no {zone}; the same code in two zones becomes one node",
              file=sys.stderr)
    cols = d.headers + list(d.ignore_columns)
    dup = {c for c in cols if cols.count(c) > 1}
    if dup:
        raise DomainError(f"a column is mapped more than once: {sorted(dup)}")
    for p in d.path:
        if p.category not in d.by_key:
            raise DomainError(f"sheet.path column {p.column!r} uses unknown category {p.category!r}")
    levels = [d.level(p.category) for p in d.path]
    if levels != sorted(levels):
        raise DomainError("sheet.path columns must be ordered from root level to leaf level")
    path_cats = {p.category for p in d.path}
    for a in d.attributes:
        if a.category not in path_cats:
            raise DomainError(f"attribute {a.key!r} targets category {a.category!r} that no path column holds")
    for cat in d.synonyms:
        if cat not in d.by_key:
            raise DomainError(f"assistant.synonyms has unknown category {cat!r}")


def parse(raw: dict) -> Domain:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(raw, schema)
    except jsonschema.ValidationError as e:
        where = "/".join(str(p) for p in e.absolute_path) or "(root)"
        raise DomainError(f"{where}: {e.message}") from None
    sheet = raw["sheet"]
    d = Domain(
        name=raw["name"],
        title=raw["title"],
        categories=tuple(Category(c["key"], c["label"], c["level"]) for c in raw["categories"]),
        id_template=raw["id"]["template"],
        sheet_name=sheet.get("sheet_name"),
        zone_column=sheet["zone_column"],
        path=tuple(PathColumn(p["column"], p["category"]) for p in sheet["path"]),
        attributes=tuple(AttributeColumn(a["column"], a["key"], a["category"])
                         for a in sheet.get("attributes", [])),
        ignore_columns=tuple(sheet.get("ignore_columns", [])),
        synonyms=raw.get("assistant", {}).get("synonyms", {}),
    )
    _check_semantics(d)
    return d


def load(path: str | Path) -> Domain:
    with open(path, encoding="utf-8") as f:
        return parse(yaml.safe_load(f))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python domain.py domain.yaml")
    try:
        dom = load(sys.argv[1])
    except DomainError as e:
        sys.exit(f"invalid domain config: {e}")
    print(f"ok  {dom.name}: {len(dom.categories)} categories, {len(dom.path)} path columns, "
          f"{len(dom.attributes)} attributes")
    print("    export headers:", ", ".join(dom.headers))
    print("    example id for code CODE-1 in zone Z1:", dom.compose_id("CODE-1", "Z1", dom.categories[0].key))
