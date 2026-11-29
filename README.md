<div align="center">

**English** · [繁體中文](README.zh-TW.md)

<h1>Gradatim</h1>

<img src="docs/images/hero.en.png" alt="Gradatim" width="100%"/>

### Know what depends on what — before something breaks.

[![License: MIT](https://img.shields.io/badge/License-MIT-4F46E5.svg)](LICENSE)
![Agent Skills](https://img.shields.io/badge/Agent%20Skills-Claude%20Code%20·%20Codex%20·%20Cursor-0D9488.svg)
![Stack](https://img.shields.io/badge/stack-Django%20·%20MySQL%20·%20PostgreSQL%20·%20HTMX-0F172A.svg)

[Quick start](#quick-start) · [What's inside](#whats-inside) · [Why Gradatim](#why-gradatim) · [Use cases](#use-cases) · [How it works](#how-it-works) · [Features](#features) · [Architecture](#architecture)

</div>

<img src="docs/images/demo.en.gif" alt="A prompt in Claude Code becomes a generated, tested and deployed Gradatim platform, then the architecture is drawn" width="100%"/>

<p align="center"><sub>Full-resolution video: <a href="docs/media/gradatim-intro.en.mp4">docs/media/gradatim-intro.en.mp4</a></sub></p>

## Quick start

Gradatim ships as a set of [Agent Skills](https://skills.sh). Describe your domain, and they generate a working platform for it.

**1. Install** in any agent that reads Agent Skills (Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot and more):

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

<details open>
<summary><b>Cursor</b>, Gemini CLI, GitHub Copilot and other Agent Skills hosts</summary>

Pick the agent with `-a`, for example `-a cursor`, `-a gemini-cli` or `-a github-copilot`. Add `-g` to install for every project instead of the current one. Update later with `npx skills update`.

</details>

<details open>
<summary><b>Manual install</b> (any agent)</summary>

```bash
git clone https://github.com/Mariiiiiio/Gradatim.git
cp -R Gradatim/skills/gradatim-* <skills directory>/
```

| Agent | User-level skills directory |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Codex | `~/.agents/skills/` |
| Cursor | `~/.cursor/skills/` |
| Gemini CLI | `~/.gemini/skills/` |
| GitHub Copilot | `~/.copilot/skills/` |

</details>

**2. Describe your domain** in plain words:

> *"Build me a dependency platform for our warehouse network. Hubs feed distribution centers, which feed stores. Here are my spreadsheet's columns: …"*

**3. Get a tested platform.** The skills write your `domain.yaml`, generate a Django project, test it against networkx on your database, and deploy it with Docker Compose or on your own machine.

**Requirements:** Python 3.10 or later, `pip install pyyaml jsonschema` for the generator, and Docker or your own MySQL 8 / PostgreSQL 16 to run the platform.

## What's inside

| Skill | What it does |
|---|---|
| `gradatim-domain` | Writes and validates `domain.yaml`: your categories, levels, ID rule and spreadsheet columns |
| `gradatim-build` | Generates the project from `domain.yaml` and the modules you pick |
| `gradatim-core` | Nodes, edges, in-memory graph, ID rule, cycle checks, audit & restore, roles, web UI |
| `gradatim-ingest` | Spreadsheet cleaning and import through a database job queue, round-trip export |
| `gradatim-assistant` | Bilingual rule-based query assistant; writes are refused by the database itself |
| `gradatim-deploy` | Docker Compose or local run, env template, CI, production checklist |
| `gradatim-verify` | Synthetic data and networkx ground truth that every generated project is tested against |

Every generated project carries its own tests. They compare upstream, downstream and shared-upstream answers against networkx, check that import, export and re-import give back the same graph, and confirm that the assistant's database account cannot write.

## Why Gradatim

In most organisations, critical dependency knowledge lives in **one enormous spreadsheet**. Each row describes a full path from a root asset down to a leaf, so the same upstream asset is copied into thousands of rows. People can read it, but nobody can quickly answer:

- **Where does this asset get what it needs?** (upstream trace)
- **If this fails, what goes down with it?** (blast radius)
- **Do these two assets share a single point of failure?**
- **Who changed this record, and can we undo it?**

**Gradatim** turns that spreadsheet into a **live, queryable dependency graph**. Operations, engineering and planning teams get instant answers, safe audited edits and a plain-language assistant. The source spreadsheet stays fully round-trippable, so your data is never locked in.

<details open>
<summary><b>About the name</b></summary>

*Gradatim* is Latin for **“step by step”**. The full name, ***Dependentia Gradatim Patefacta***, means *“dependencies, revealed step by step.”* That mirrors how the platform works: the tree opens one level at a time, and any chain can be traced one hop at a time. Its initials, **D · G · P**, come from the original working title, *Dependency Graph Platform*.

</details>

## Use cases

<img src="docs/images/use-cases.en.png" alt="Use cases" width="100%"/>

| Domain | Typical question | Capability used |
|---|---|---|
| **IT & cloud infrastructure** | “If DB-01 goes down, which services break?” | Downstream impact analysis |
| **Manufacturing BOM & supply chain** | “Supplier S1 is late. Which products are at risk?” | Multi-level impact across the BOM |
| **Logistics & distribution** | “Where does Store 22 ultimately get its stock?” | Upstream path trace |
| **Maintenance planning** | “Can we take this asset offline tonight? Who must be notified?” | Impact list + export |
| **Risk & compliance** | “Show every change to this asset last quarter, and roll back one.” | Audit trail + restore |

## How it works

<img src="docs/images/how-it-works.en.png" alt="How it works" width="100%"/>

1. **Import.** Upload the existing spreadsheet. No reformatting needed.
2. **Clean & validate.** Merged cells, subtotal rows and blank rows are handled automatically, and every column is checked against one schema definition.
3. **Build the graph.** Repeated rows collapse into unique nodes and directed edges. Cycles are blocked before they are written.
4. **Answer & act.** Trace, analyse impact, edit with full history, or export back to the original format.

## Features

| | Capability | What you get |
|---|---|---|
| 🔍 | **Smart search** | Full-text search with multi-filter, results grouped the same way as the tree |
| 🌳 | **Interactive dependency tree** | Lazy-loaded from the root, jump-to-node, leaf statistics per branch |
| 💥 | **Impact analysis** | Everything downstream of a node, before you replace, disable or remove it |
| 🔗 | **Shared-upstream detection** | Find hidden single points of failure between any two assets |
| ✏️ | **Guided data maintenance** | Hierarchy-aware forms, live ID preview, replace / remove with impact preview |
| 🕓 | **Audit trail & one-click restore** | Before/after values for every write; restore single changes or whole batches |
| 📥 | **Background import** | Live progress bar, cancel anytime, downloadable issue list |
| 📤 | **Round-trip export** | Rebuild the original spreadsheet from the graph and re-import it unchanged |
| 📴 | **Offline snapshot** | A single self-contained HTML file for drills and sites without connectivity |
| 🩺 | **Data-quality checks** | Cycles, orphans, multiple roots, hierarchy violations, capacity overruns |
| 💬 | **Plain-language assistant** | Ask in natural language; strictly read-only; runs fully on-premises |
| 🔐 | **Role-based access** | Viewer / editor / admin, with a full audit log of assistant queries |

### Design highlights

- **Instant answers without heavy infrastructure.** The whole graph lives in process memory. Instances stay in sync through a tiny shared version number, so there's no per-request serialisation and no graph database to run.
- **No message broker.** The database doubles as the job queue (`SELECT … FOR UPDATE SKIP LOCKED`), and the UI follows progress by HTMX polling.
- **An assistant that cannot write, by construction.** It is read-only at three layers: a SELECT-only database account, an ORM router that raises on any write, and an API that rejects write intents.
- **Works in closed networks.** The default assistant uses rule-based intent parsing and needs no LLM or outbound connection. An external chat platform can be plugged in when allowed.
- **No lock-in.** A lossless round-trip back to the original spreadsheet format is a first-class feature, not an afterthought.
- **Single source of truth.** ID composition, column schema and spec parsing are each implemented exactly once.

## Architecture

<img src="docs/images/architecture.en.png" alt="System architecture" width="100%"/>

Full design notes are in **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**: the data model, graph caching, the import pipeline, cycle detection, audit/restore, the query assistant and access control.

<details open>
<summary><b>Tech stack</b></summary>

| Layer | Choice |
|---|---|
| Web framework | Django |
| Database | MySQL 8 or PostgreSQL 16 (recursive CTE) |
| Front end | HTMX + Alpine.js, server-rendered, no build step |
| Spreadsheets | openpyxl |
| Background jobs | Database-backed queue + standalone worker |
| Shared cache | The database (default) or Redis |
| Chat channel (optional) | Bot Framework Web Chat · Direct Line |

</details>

## About

The design documents and the skills are an independent, from-scratch implementation of the architecture. The repository contains no proprietary code and no real data. All names, IDs and figures are illustrative.

Licensed under [MIT](LICENSE).
