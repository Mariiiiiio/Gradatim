**English** · [繁體中文](ARCHITECTURE.zh-TW.md)

# System Architecture

<img src="images/architecture.en.png" alt="System architecture" width="100%"/>

This document describes the platform's overall architecture, data model and key design decisions.
All names, IDs and figures are illustrative.

---

## 1. Problem model

- **Node**: an asset with a category, a zone and a status (active / inactive)
- **Edge**: a directed dependency, upstream → downstream
- **Hierarchy**: root → intermediate → container → leaf
- **Source data**: a wide-format spreadsheet where each row is one complete root-to-leaf path

Goals:

1. Normalise the path-per-row spreadsheet into a graph of nodes and edges
2. Trace in both directions on the graph (upstream path / downstream impact)
3. Let users maintain the graph safely, with audit and restore
4. Rebuild the original spreadsheet from the graph (round-trip), so data is never locked in

---

## 2. Overall architecture

```mermaid
flowchart LR
    subgraph Client
        B[Browser<br/>HTMX + Alpine.js]
        W[Assistant widget]
        C[External chat platform<br/>connector]
    end

    subgraph App["Web Application"]
        MW[Login middleware<br/>HTMX / API aware]
        V[Page & partial views]
        API["Assistant API"]
        SVC[Write services / ID rules / audit]
        GS[Graph snapshot<br/>in process memory]
        ETL[Clean → validate → import]
        JOB[Job queue<br/>stored in DB]
        AG[Intent parser → read-only query → graph algorithms]
        R[Read-only scope DB router]
    end

    subgraph Storage
        DB[(Primary DB connection)]
        RO[(Read-only account connection)]
        SC[(Shared cache<br/>version number only)]
        FS[File store<br/>uploads · exports · snapshots]
    end

    WK[Worker<br/>separate process]

    B --> MW --> V --> SVC --> DB
    V --> GS
    V --> JOB
    W --> API
    C -->|API key| API
    API --> AG --> R
    R -->|read| RO
    AG --> GS
    GS <-->|version| SC
    GS --> DB
    WK --> JOB --> ETL --> DB
    ETL --> FS
```

Every interaction is a server-rendered HTML partial swapped in by HTMX. Alpine.js only
handles pure UI state such as collapsibles and dialogs. There is no SPA and no front-end bundling.

---

## 3. Data model

```mermaid
erDiagram
    Node ||--o| PathSummary : "path summary"
    Node ||--o{ ContainerSlot : "container slots"
    Node ||--o{ Edge : "from"
    Node ||--o{ Edge : "to"
    RawBatch ||--o{ RawRow : "source rows"
    Job ||--o{ JobIssue : ""
    User ||--|| UserProfile : "role"

    Node {
        string node_id PK "composite ID"
        string base_code "source code (group key)"
        string category "determines hierarchy level"
        string zone
        string status
    }
    Edge {
        string from_node FK
        string to_node FK
    }
    ChangeLog {
        string table_name
        string record_id
        string action
        text old_value
        text new_value
        string operator
    }
```

| Entity | Role |
| --- | --- |
| Node | Graph vertex |
| Edge | Directed graph edge |
| PathSummary | Denormalised summary of a leaf's upstream chain, for fast list views |
| ContainerSlot | Slot details inside a container node (bounded) |
| RawBatch / RawRow | Original spreadsheet rows, so export can recover data that has no DB column |
| ChangeLog | Before/after values for every write; supports restore |
| Job / JobIssue | Background import/export jobs and structured issues |
| Snapshot | Records of generated offline HTML files |
| Assistant* | Assistant synonyms, query cache and audit log |

### 3.1 Hierarchy rule

The back end enforces “child level ≥ parent level”. The UI's type suggestions are hints only.
The real guard is server-side.

### 3.2 ID composition: one implementation

A node ID is composed of *code + zone + positional attributes*.
**Import, form-based creation and reverse export all call the same module.**
If each path built its own IDs, old and new data would split into two naming schemes
and group merging would silently break.

---

## 4. Core mechanisms

### 4.1 Graph snapshot with cross-process invalidation

The whole graph is loaded into plain in-memory structures **inside each process**.
The shared cache stores only a **version number**.

```text
Read:  compare the shared-cache version
         ├─ same      → use the in-process snapshot (zero serialisation)
         └─ different → rebuild from the database
Write a node or edge → version += 1 → every process rebuilds on its next read
```

Serialising the whole snapshot into a cache would move megabytes on every request.
Syncing only a version number costs almost nothing, and it invalidates correctly even when
the web server and the worker are separate processes. If the shared cache is unavailable,
the system degrades to an in-process version and logs a warning.

### 4.2 Grouped queries

The slots inside one container are distinct nodes, but users want to see them as one group.
Group key = `(base_code, category, set of parents)`, exactly the rule the tree uses when expanding.
The ORM can't express nested aggregation, so this uses raw SQL with two levels of `GROUP BY`.
The filter conditions are taken from the SQL that the caller's queryset generates, so filtering
logic is never duplicated.

### 4.3 Import pipeline

```mermaid
sequenceDiagram
    participant U as User
    participant V as Web
    participant J as Job (DB)
    participant W as Worker
    U->>V: Upload spreadsheet
    V->>J: INSERT status=PENDING
    loop HTMX polling
        U->>V: GET progress
        V->>J: Read progress
    end
    W->>J: Claim job (SELECT … FOR UPDATE SKIP LOCKED)
    W->>W: Clean: unmerge cells, drop subtotal & blank rows, add derived columns
    W->>W: Validate columns against the single schema definition
    W->>W: Write in chunked transactions, savepoint per row
    W->>W: Compare graph health before vs. after
    W->>J: DONE / FAILED / CANCELLED
```

- **No Celery.** The database is the job queue and HTMX polls it, so there is no broker to operate.
- Three ways to run the worker, all sharing one entry point: a long-running service, a scheduled single run, or a thread during development.
- Jobs whose heartbeat times out are reclaimed automatically, and a job can be cancelled mid-run.
- Audit modes are `full / summary / none`. A bulk import can write a single summary entry so the audit table doesn't explode.
- A failing row affects only that row. Issues are returned as a structured list and can be downloaded as CSV.

### 4.4 Single schema source

Cleaning, import, export and validation all reference **one column definition**, so column
order can never drift.

### 4.5 Reverse export

One row per leaf node. The graph snapshot and all container details are loaded once, then each row
is assembled in memory by walking from leaf to root. This avoids one query per leaf. After export,
the file can be dry-run imported automatically to verify the round-trip.

### 4.6 Graph integrity checks

| Check | Approach | Why |
| --- | --- | --- |
| Cycle before write | Recursive CTE over the target's ancestors | A single-point query is cheapest in the database |
| Cycles across the whole graph | Kahn topological peeling (non-recursive) | Recursive DFS hits the recursion limit; a full-graph CTE builds a transitive closure that overflows temp tables |
| Others | Orphans, multiple roots, container overflow, slot-sequence gaps, un-refined generic categories | |

### 4.7 Change log & restore

Every write goes through one set of audit functions. **Replace** and **remove** run an
**impact analysis** first: which downstream nodes would be cut off and which edges must be
re-linked. They execute only after confirmation, and every row they touch shares one group key,
so the whole batch can be restored in one step.

### 4.8 Offline snapshot

The data for a chosen subtree is **embedded** into a single HTML file rather than fetched at
runtime, so the file works fully offline once generated.

---

## 5. Query assistant

### 5.1 Two integration tracks

| Track | Front end | Intent understanding | Auth |
| --- | --- | --- | --- |
| A (default) | Built-in widget | Rule-based (keywords + token splitting) | Web session |
| B (optional) | Bot Framework Web Chat | External chat platform | API key / short-lived token |

Track A **depends on no LLM or external service** and works inside a closed network.
In track B the long-lived secret stays on the server, and the browser only receives a short-lived token.

### 5.2 Request flow

```text
User input
  → Intent parsing
       · Write intent (create / update / delete …) → refused
       · Intent → search / path / impact / relationship / change_log
       · Node-code extraction: split into tokens first, then filter
         (handles hyphens, leading digits and other ID shapes)
  → Read-only query (inside the read-only scope)
       · Resolve node: exact → base code → prefix, avoiding neighbouring codes
       · Graph algorithms: ancestors, descendants, shared upstream, duplicate-path folding
  → Unified response { status, query_type, speech, blocks[], data, source_tables }
  → Audit write (outside the read-only scope)
```

### 5.3 Three-layer read-only guard

1. **Database account.** The assistant connects with a dedicated account that has `SELECT` privilege only.
2. **ORM router.** A thread-local context manager marks a “read-only scope”. Inside it, the router sends reads of business tables to the read-only connection and raises on any write. Existing query code needs no changes to run read-only for the assistant.
3. **API layer.** Write intents are refused outright, and endpoints call query functions only.

The assistant's own knowledge, cache and audit tables are outside the router's scope and always
use the primary connection.

---

## 6. Access control & sessions

| Role | Can do |
| --- | --- |
| viewer | Search & export, dependency tree, download offline snapshots, assistant |
| editor | + data maintenance, edge maintenance, import / reverse export, change log & restore |
| admin | + user management, create / delete offline snapshots |

- On insufficient permission, HTMX requests get `403` with `HX-Trigger` (shown as a toast) instead of a 302, so a full error page is never swapped into a partial container.
- Unauthenticated HTMX requests get `401` with `HX-Redirect`, so the browser does a full-page redirect. API paths get a 401 JSON response.
- Sessions use sliding expiry and end when the browser closes (designed for shared terminals).

---

## 7. Design principles

- **One implementation.** ID composition, column schema and spec parsing each exist exactly once, and everything else calls them.
- **New features don't modify existing queries.** The assistant is layered on top through the router and a separate graph-algorithm module.
- **Every piece of infrastructure removed is one less failure point.** The database doubles as the job queue, the shared cache can fall back to the database, and the front end has no build step.
- **Fail safe by default.** Debug mode is off unless enabled, secrets come only from environment variables, and the assistant defaults to closed-network operation.

## 8. Design highlights

- **Instant answers without heavy infrastructure.** The whole graph lives in process memory. Instances stay in sync through a tiny shared version number, so there's no per-request serialisation and no graph database to run.
- **No message broker.** The database doubles as the job queue (`SELECT … FOR UPDATE SKIP LOCKED`), and the UI follows progress by HTMX polling.
- **An assistant that cannot write, by construction.** It is read-only at three layers: a SELECT-only database account, an ORM router that raises on any write, and an API that rejects write intents.
- **Works in closed networks.** The default assistant uses rule-based intent parsing and needs no LLM or outbound connection. An external chat platform can be plugged in when allowed.
- **No lock-in.** A lossless round-trip back to the original spreadsheet format is a first-class feature, not an afterthought.
- **Single source of truth.** ID composition, column schema and spec parsing are each implemented exactly once.
