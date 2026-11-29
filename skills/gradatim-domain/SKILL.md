---
name: gradatim-domain
description: "Write and validate the domain.yaml that describes a user's own dependency domain (node categories and levels, node-ID rule, spreadsheet column mapping) for a Gradatim dependency-graph platform. Use when someone wants to model their assets, BOM, network or services as a dependency graph, or asks to create or fix a domain.yaml. 撰寫與驗證 Gradatim 的領域設定檔 domain.yaml（節點類別與層級、ID 規則、試算表欄位對應）；當使用者想把自己的資產、BOM、網路或服務建成依賴圖時使用。"
---

# Gradatim domain config

Every other Gradatim skill reads one file, `domain.yaml`. Get it right first.

## Steps

1. Find out from the user, in their words: the levels from root to leaf, the spreadsheet's column headers exactly as written, which column splits the data into zones (site, region, environment, plant), and which extra columns belong to which level.
2. Copy the closest example from `examples/` (relative to this skill's directory): `it-infra.yaml`, `bom.yaml`, `logistics.yaml`, or `irrigation.yaml` (Chinese column headers). Edit it. Do not write one from scratch.
3. Validate. Needs `pip install pyyaml jsonschema`.
   ```
   python scripts/domain.py path/to/domain.yaml
   ```
   Fix every error it prints and run it again until it says `ok`. The schema is `domain.schema.json`.

## Rules the validator enforces

- `categories[].level` orders the hierarchy. A child may sit at the same level as its parent or deeper, never higher.
- `sheet.path` lists the columns that hold node codes, ordered root to leaf. A row may leave any of them blank.
- `id.template` builds every node ID from `{code}`, `{zone}`, `{category}` and must contain `{code}`. `scripts/domain.py` (`Domain.compose_id`) is the only implementation in the whole system. Generated code imports it; never rebuild IDs elsewhere.
- Each spreadsheet column is mapped once. Columns to keep but ignore go in `sheet.ignore_columns`. Any other header fails the import.

## Decisions to raise with the user

- Leave `{zone}` out of `id.template` only when codes are unique across zones. Otherwise the same code in two zones merges into one node.
- Leave `{category}` out only when no two categories can share a code.
- Characters other than letters, digits, `_`, `-`, `.` become `-` in IDs. Pick separators from that set so IDs read as expected.

Next: the `gradatim-build` skill generates the project from this file.

---

## 中文摘要

所有 Gradatim skill 都只讀一份 `domain.yaml`。先從 `examples/` 挑最接近的範例修改，再執行 `python scripts/domain.py domain.yaml` 驗證，直到顯示 `ok`。層級由 `categories[].level` 決定，子節點只能同層或更深；`sheet.path` 依根到葉排列；`id.template` 必須含 `{code}`，而且全系統只有 `Domain.compose_id` 這一份 ID 實作。若代號會跨區域重複，`id.template` 一定要包含 `{zone}`。
