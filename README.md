<div align="center">

<h1><img src="docs/images/hero.en.png" alt="Gradatim. Dependencies, revealed step by step." width="100%"></h1>

**Agent skills that turn your dependency spreadsheet into a tested, deployable graph platform.<br>Upstream trace, impact analysis, audited edits, round-trip export and a read-only assistant.**

[![CI](https://img.shields.io/github/actions/workflow/status/Mariiiiiio/Gradatim/skills.yml?branch=main&style=flat-square&label=CI)](https://github.com/Mariiiiiio/Gradatim/actions/workflows/skills.yml)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-Claude%20Code%20·%20Codex%20·%20Cursor-0D9488?style=flat-square)](#install)
[![Databases](https://img.shields.io/badge/database-MySQL%20·%20PostgreSQL-4F46E5?style=flat-square)](#how-it-works)
[![MIT license](https://img.shields.io/badge/license-MIT-555555?style=flat-square)](LICENSE)

**English** · [繁體中文](README.zh-TW.md)

[Install](#install) · [How it compares](#how-it-compares) · [What it makes](#what-it-makes) · [Use cases](#use-cases) · [How it works](#how-it-works) · [It's working if…](#its-working-if) · [When not to use](#when-not-to-use)

<b>Install:</b> <code>npx skills add Mariiiiiio/Gradatim --skill '*'</code>

<br>

<img src="docs/images/demo.en.gif" alt="A prompt in Claude Code becomes a generated, tested and deployed Gradatim platform, then the architecture is drawn" width="100%">

<sub>Full-resolution video: <a href="docs/media/gradatim-intro.en.mp4">docs/media/gradatim-intro.en.mp4</a></sub>

</div>

<br>

Ask your agent in plain words:

- *"Build a dependency platform for our services. Regions host clusters, clusters run databases and caches, and services depend on them. Use PostgreSQL."*
- *"Our BOM spreadsheet goes supplier, material, component, assembly, product. Which products are at risk when a supplier is late?"*
- *"Hubs feed distribution centers, which feed stores. Import this Excel file and deploy it with Docker."*

The agent writes your `domain.yaml`, generates a Django project, tests it against networkx on your own database, and deploys it with Docker Compose or on your machine.

## Install

Works with any agent that reads Agent Skills, including Claude Code, Codex, Cursor, Gemini CLI and GitHub Copilot:

```bash
npx skills add Mariiiiiio/Gradatim --skill '*'
```

Install all seven skills together. `gradatim-build` reads the other skills' templates from the folders next to it.

<details open>
<summary><b>Claude Code</b>: plugin marketplace (recommended, gets updates)</summary>

```text
/plugin marketplace add Mariiiiiio/Gradatim
/plugin install gradatim@gradatim
```

To follow updates, run `/plugin`, open **Marketplaces**, select **gradatim** and choose **Enable auto-update**.

</details>

<details open>
<summary><b>Codex</b></summary>

```bash
npx skills add Mariiiiiio/Gradatim --skill '*' -a codex        # this project: .agents/skills/
npx skills add Mariiiiiio/Gradatim --skill '*' -a codex -g     # every project: ~/.agents/skills/
```

Start a new Codex session after installing.

</details>

<details>
<summary><b>Cursor</b>, Gemini CLI, GitHub Copilot and other Agent Skills hosts</summary>

Pick the agent with `-a`, for example `-a cursor`, `-a gemini-cli` or `-a github-copilot`. Add `-g` to install for every project instead of the current one. Update later with `npx skills update`.

</details>

<details>
<summary><b>Manual install</b> (any agent)</summary>

```bash
git clone https://github.com/Mariiiiiio/Gradatim.git
cp -R Gradatim/skills/gradatim-* <skills directory>/
```

| Agent | User-level skills directory |
| --- | --- |
| Claude Code | `~/.claude/skills/` |
| Codex | `~/.agents/skills/` |
| Cursor | `~/.cursor/skills/` |
| Gemini CLI | `~/.gemini/skills/` |
| GitHub Copilot | `~/.copilot/skills/` |

</details>

**Requirements:** Python 3.10 or later, `pip install pyyaml jsonschema` for the generator, and Docker or your own MySQL 8 / PostgreSQL 16 to run the platform.

## How it compares

Most teams keep dependency knowledge in one large spreadsheet, where each row is a full path from a root asset down to a leaf. People can read it, but nobody can quickly say what breaks when one asset fails.

| | Spreadsheet | CMDB or graph database | Gradatim |
| --- | --- | --- | --- |
| You build it by | Maintaining rows by hand | Modelling a schema and loading data yourself | Describing your domain to your agent |
| Upstream and impact questions | Filters and lookups | Queries you write | One click, or ask in plain words |
| Shared single points of failure | Not practical | Custom queries | Built in |
| Who changed what | File version history | Depends on the product | Audit trail with one-click restore |
| Your spreadsheet | Is the system | Imported once | Round-trips: export rebuilds it losslessly |
| Proof the answers are right | Manual checks | Up to you | Every generated project is tested against networkx |
| Runs on | Anywhere | A server or a SaaS | Docker Compose, or your own MySQL / PostgreSQL |

The downsides are real. The assistant is rule-based: it understands a fixed set of question types (search, upstream, impact, shared upstream, change log), not open-ended conversation. The graph is held in each process's memory, so it is sized for spreadsheet-scale data, not millions of nodes. And it is generated code you own and maintain, not a hosted product.

## What it makes

Real screens from a platform generated for an irrigation network (reservoirs, pump stations, main pipelines, irrigation zones, seedbeds).

<table>
<tr>
  <td align="center" valign="top" width="33%"><a href="docs/images/gallery/dashboard.png"><img src="docs/images/gallery/dashboard.png" alt="Dashboard"></a><br><b>Dashboard</b><br><sub>Graph size per category and live integrity checks</sub></td>
  <td align="center" valign="top" width="33%"><a href="docs/images/gallery/tree.png"><img src="docs/images/gallery/tree.png" alt="Dependency tree"></a><br><b>Dependency tree</b><br><sub>Opens one level at a time from the roots</sub></td>
  <td align="center" valign="top" width="33%"><a href="docs/images/gallery/upstream.png"><img src="docs/images/gallery/upstream.png" alt="Upstream paths"></a><br><b>Upstream paths</b><br><sub>Every path from a seedbed back to its reservoirs</sub></td>
</tr>
<tr>
  <td align="center" valign="top"><a href="docs/images/gallery/impact.png"><img src="docs/images/gallery/impact.png" alt="Downstream impact"></a><br><b>Downstream impact</b><br><sub>Everything affected if a pump station goes down</sub></td>
  <td align="center" valign="top"><a href="docs/images/gallery/changes.png"><img src="docs/images/gallery/changes.png" alt="Change log"></a><br><b>Change log</b><br><sub>Every edit grouped by operation, each with Restore</sub></td>
  <td align="center" valign="top"><a href="docs/images/gallery/assistant.en.png"><img src="docs/images/gallery/assistant.en.png" alt="Query assistant"></a><br><b>Query assistant</b><br><sub>Plain-language questions, strictly read-only</sub></td>
</tr>
</table>

The full feature list is in [docs/FEATURES.md](docs/FEATURES.md).

## Use cases

<img src="docs/images/use-cases.en.png" alt="Use cases" width="100%">

| Domain | Typical question | Capability used |
| --- | --- | --- |
| **IT & cloud infrastructure** | “If DB-01 goes down, which services break?” | Downstream impact analysis |
| **Manufacturing BOM & supply chain** | “Supplier S1 is late. Which products are at risk?” | Multi-level impact across the BOM |
| **Logistics & distribution** | “Where does Store 22 ultimately get its stock?” | Upstream path trace |
| **Maintenance planning** | “Can we take this asset offline tonight? Who must be notified?” | Impact list + export |
| **Risk & compliance** | “Show every change to this asset last quarter, and roll back one.” | Audit trail + restore |

## What's inside

| Skill | What it does |
| --- | --- |
| `gradatim-domain` | Writes and validates `domain.yaml`: your categories, levels, ID rule and spreadsheet columns |
| `gradatim-build` | Generates the project from `domain.yaml` and the modules you pick |
| `gradatim-core` | Nodes, edges, in-memory graph, ID rule, cycle checks, audit & restore, roles, web UI |
| `gradatim-ingest` | Spreadsheet cleaning and import through a database job queue, round-trip export |
| `gradatim-assistant` | Bilingual rule-based query assistant; writes are refused by the database itself |
| `gradatim-deploy` | Docker Compose or local run, env template, CI, production checklist |
| `gradatim-verify` | Synthetic data and networkx ground truth that every generated project is tested against |

## How it works

<img src="docs/images/how-it-works.en.png" alt="How it works" width="100%">

1. **Import.** Upload the existing spreadsheet. No reformatting needed.
2. **Clean & validate.** Merged cells, subtotal rows and blank rows are handled automatically, and every column is checked against one schema definition.
3. **Build the graph.** Repeated rows collapse into unique nodes and directed edges. Cycles are blocked before they are written.
4. **Answer & act.** Trace, analyse impact, edit with full history, or export back to the original format.

<img src="docs/images/architecture.en.png" alt="System architecture" width="100%">

Full design notes, including the design highlights, are in **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

<details>
<summary><b>Tech stack</b></summary>

| Layer | Choice |
| --- | --- |
| Web framework | Django |
| Database | MySQL 8 or PostgreSQL 16 (recursive CTE) |
| Front end | HTMX + Alpine.js, server-rendered, no build step |
| Spreadsheets | openpyxl |
| Background jobs | Database-backed queue + standalone worker |
| Shared cache | The database (default) or Redis |
| Chat channel (optional) | Bot Framework Web Chat · Direct Line |

</details>

## It's working if…

- `python manage.py test verify` passes on your database. It checks upstream, downstream and shared-upstream answers against networkx, the import, export and re-import round trip, and that the assistant's account cannot write.
- `/login/` returns 200 and the dashboard shows **Integrity ok**.
- Exporting and re-importing gives the same node and edge counts.
- Asking the assistant to delete something returns a refusal, and nothing changes.
- `python skills/gradatim-verify/scripts/ui_check.py http://127.0.0.1:8000 USER PASSWORD` passes: the tree opens three levels and the assistant panel stays hidden until you open it.

## When not to use

- **You need open-ended conversation.** The built-in assistant answers a fixed set of question types. It does not call a language model.
- **Your graph has millions of nodes or changes many times a second**, such as telemetry streams. The whole graph is held in memory and rebuilt on change.
- **Your dependencies contain cycles by design.** Gradatim refuses any edge that would create a cycle.
- **You can only use SQLite or a non-relational database.** It needs MySQL 8 or PostgreSQL 16, which enforce the assistant's read-only account.
- **You want a hosted service.** Gradatim generates code that you run and maintain.
- **You run locally on Windows.** `run_local.ps1` has not been tested yet; use Docker Compose.

## About

<details>
<summary><b>About the name</b></summary>

*Gradatim* is Latin for **“step by step”**. The full name, ***Dependentia Gradatim Patefacta***, means *“dependencies, revealed step by step.”* That mirrors how the platform works: the tree opens one level at a time, and any chain can be traced one hop at a time. Its initials, **D · G · P**, come from the original working title, *Dependency Graph Platform*.

</details>

The design documents and the skills are an independent, from-scratch implementation of the architecture. The repository contains no proprietary code and no real data. All names, IDs and figures are illustrative.

Licensed under [MIT](LICENSE).
