"""Turn a raw workbook into clean rows keyed by the domain's column names. Pure: no database, no printing."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Literal, Mapping

from openpyxl.workbook import Workbook

EMPTY_TOKENS = frozenset({"", "nan", "NaN", "None"})
SUMMARY_WORD = re.compile(r"^(grand\s*total|sub\s*total|total|sum|合計|小計|總計|合计|小计|总计)\b", re.IGNORECASE)

Severity = Literal["error", "warning"]


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    row: int | None = None
    column: str | None = None
    severity: Severity = "error"


@dataclass(frozen=True)
class SheetRow:
    number: int
    values: Mapping[str, str]


@dataclass(frozen=True)
class CleanSheet:
    sheet: str
    headers: tuple[str, ...]
    rows: tuple[SheetRow, ...] = ()
    issues: tuple[Issue, ...] = ()
    blank_rows: int = 0
    summary_rows: int = 0

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)


def clean_cell(value) -> str | None:
    """One cell as a trimmed string, or None when it is empty in any of the ways spreadsheets say empty."""
    if value is None:
        return None
    if isinstance(value, bool):
        text = "TRUE" if value else "FALSE"
    elif isinstance(value, float):
        text = str(int(value)) if value.is_integer() else repr(value)
    elif isinstance(value, (dt.datetime, dt.date, dt.time)):
        text = value.isoformat()
    else:
        text = str(value).strip()
    return None if text in EMPTY_TOKENS else text


def _header_key(name: str) -> str:
    return " ".join(name.split()).casefold()


def pick_sheet(wb: Workbook, sheet_name: str | None):
    if sheet_name is None:
        return wb.worksheets[0], None
    if sheet_name in wb.sheetnames:
        return wb[sheet_name], None
    return None, Issue("missing_sheet", f"sheet {sheet_name!r} not found; the workbook has {wb.sheetnames}")


def fill_merged(ws) -> int:
    """Unmerge every merged range and give each of its cells the top-left value."""
    ranges = list(ws.merged_cells.ranges)
    for rng in ranges:
        value = ws.cell(rng.min_row, rng.min_col).value
        ws.unmerge_cells(str(rng))
        for row in ws.iter_rows(min_row=rng.min_row, max_row=rng.max_row,
                                min_col=rng.min_col, max_col=rng.max_col):
            for cell in row:
                cell.value = value
    return len(ranges)


def map_headers(raw: list[str | None], wanted: list[str], ignored: list[str]) -> tuple[dict[int, str], list[Issue]]:
    """Column index -> canonical name for every recognised header; issues for missing, unknown and duplicates."""
    canonical = {_header_key(c): c for c in [*wanted, *ignored]}
    by_index, issues, seen = {}, [], {}
    for i, name in enumerate(raw):
        if name is None:
            continue
        canon = canonical.get(_header_key(name))
        if canon is None:
            issues.append(Issue("unknown_column", f"column {name!r} is not in the domain and is ignored",
                                column=name, severity="warning"))
            continue
        if canon in seen:
            issues.append(Issue("duplicate_column", f"column {canon!r} appears more than once", column=canon))
            continue
        if name != canon:
            issues.append(Issue("renamed_column", f"column {name!r} read as {canon!r}", column=canon,
                                severity="warning"))
        seen[canon] = i
        by_index[i] = canon
    for col in wanted:
        if col not in seen:
            issues.append(Issue("missing_column", f"column {col!r} is missing", column=col, severity="warning"))
    return by_index, issues


def is_summary(cells: list[str | None], width: int) -> bool:
    """A total row: its first non-empty cell starts with a summary word and most of the row is empty."""
    filled = [c for c in cells if c is not None]
    return bool(filled) and bool(SUMMARY_WORD.match(filled[0])) and len(filled) <= max(2, width // 2)


def clean_workbook(wb: Workbook, domain) -> CleanSheet:
    ws, missing = pick_sheet(wb, domain.sheet_name)
    if missing:
        return CleanSheet(sheet="", headers=(), issues=(missing,))
    fill_merged(ws)
    grid = ([clean_cell(v) for v in row] for row in ws.iter_rows(values_only=True))
    header_number, raw_headers = 0, None
    for header_number, cells in enumerate(grid, start=1):
        if any(c is not None for c in cells):
            raw_headers = cells
            break
    if raw_headers is None:
        return CleanSheet(sheet=ws.title, headers=(), issues=(Issue("empty_sheet", f"sheet {ws.title!r} is empty"),))

    by_index, issues = map_headers(raw_headers, domain.headers, list(domain.ignore_columns))
    present = set(by_index.values())
    if domain.zone_column not in present:
        issues.append(Issue("missing_zone_column", f"the zone column {domain.zone_column!r} is required",
                            column=domain.zone_column))
    if not present & {p.column for p in domain.path}:
        issues.append(Issue("no_path_columns", "none of the path columns "
                            f"{[p.column for p in domain.path]} is present"))
    keep = set(domain.headers)
    rows, blank, summary = [], 0, 0
    for number, cells in enumerate(grid, start=header_number + 1):
        if all(c is None for c in cells):
            blank += 1
            continue
        if is_summary(cells, len(raw_headers)):
            summary += 1
            issues.append(Issue("summary_row", f"summary row dropped: {[c for c in cells if c]}", row=number,
                                severity="warning"))
            continue
        values = {by_index[i]: c for i, c in enumerate(cells)
                  if c is not None and i in by_index and by_index[i] in keep}
        rows.append(SheetRow(number, values))
    headers = tuple(c for c in domain.headers if c in present)
    return CleanSheet(ws.title, headers, tuple(rows), tuple(issues), blank, summary)


def clean_file(path, domain) -> CleanSheet:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(path, data_only=True)
    except Exception as e:  # openpyxl raises many unrelated types for a corrupt or non-xlsx file
        return CleanSheet(sheet="", headers=(), issues=(Issue("unreadable_file", f"cannot read workbook: {e}"),))
    try:
        return clean_workbook(wb, domain)
    finally:
        wb.close()
