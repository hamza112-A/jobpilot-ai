# JobPilot AI — System Architecture

## 0. Approved Amendments (Post-Review)

The following amendments were approved after initial review and are
reflected throughout this document:

1. **Single scheduler-owning backend process.** Exactly one backend process
   owns the APScheduler instance. Manual fetch triggers and scheduled fetch
   triggers for the same source share a run-lock so they cannot execute
   concurrently (see §3.2, §3.3).
2. **Execution history in the data model.** `DiscoveryRun` and
   `SourceExecution` entities are added to track automation runs, failures,
   duration, and new-job counts (see §5).
3. **Database-level deduplication and timestamp precision.** Deduplication
   is enforced with a database unique constraint, not just application
   logic, and `Job` distinguishes `posted_at`, `discovered_at`, and
   `last_seen_at` (see §5).
4. **Playwright is not a prerequisite for AI.** The two are independent;
   Playwright is used only when a specific, ToS/robots.txt-verified source
   requires JS rendering (see §3.4, §3.7).
5. **AI enrichment stays optional and non-blocking.** Already a core
   constraint (see §3.7); reaffirmed here as a standing architectural rule,
   not just an MVP-phase detail.

## 1. Purpose

This document describes the MVP architecture for JobPilot AI and the
reasoning behind each major technical decision. The guiding principle is:
**simplest thing that satisfies the product requirements and the resource
constraints**, not the most scalable or "production-grade" design. This is a
learning/portfolio project, so the architecture favors clarity and a clean
story over premature robustness.

## 2. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         Docker Compose                             │
│                                                                     │
│  ┌──────────────┐      ┌──────────────────┐      ┌─────────────┐ │
│  │   Next.js     │ HTTP │     FastAPI        │ SQL │ PostgreSQL  │ │
│  │   Frontend    │◄────►│     Backend        │◄───►│             │ │
│  │  (TypeScript, │      │  (REST API,        │     │             │ │
│  │   Tailwind)   │      │   APScheduler,      │     └─────────────┘ │
│  └──────────────┘      │   Playwright jobs)  │                     │
│                         └─────────┬──────────┘                     │
│                                   │                                 │
│                                   │ outbound HTTPS                  │
│                                   ▼                                 │
│                    ┌──────────────────────────┐                    │
│                    │  External sources:         │                  │
│                    │  - Job board APIs/RSS      │                  │
│                    │  - Career pages (Playwright)│                 │
│                    │  - Groq API (optional, AI) │                  │
│                    └──────────────────────────┘                    │
└─────────────────────────────────────────────────────────────────┘
```

Everything runs on one machine via `docker compose up`. There is no
load balancer, message queue, or separate worker cluster — a single FastAPI
process hosts both the API and the background scheduler for the MVP.

## 3. Components

### 3.1 Frontend — Next.js + TypeScript + Tailwind CSS
**Role:** Dashboard UI — job list/kanban, profile/source configuration,
search and filter, job detail view with AI summary/fit assessment.

**Why Next.js:** Gives file-based routing, API-less server rendering where
useful, and a conventional React setup that's easy to extend. TypeScript
catches shape mismatches against the FastAPI response contracts early.
Tailwind keeps styling fast and consistent without hand-rolling a design
system for a solo MVP.

**Why not a heavier framework or a server-rendered-only approach:** The
dashboard is read-heavy with some interactive state (drag between status
columns, filters). A SPA-style client with Next.js's hybrid rendering is
enough; there's no need for a separate state-management library at MVP
scale — React state + fetch to FastAPI suffices.

### 3.2 Backend — Python + FastAPI
**Role:** REST API for the frontend; owns the scheduler that triggers
scraping jobs; owns the filtering/scoring logic; orchestrates optional AI
calls to Groq; all database access.

**Why FastAPI:** Python is the natural choice because Playwright, scraping
logic, and AI prompt orchestration are all easier to write and maintain in
Python than in a Node backend, and it avoids running two backend languages.
FastAPI specifically gives async support (useful for I/O-bound scraping and
API calls), automatic OpenAPI docs (useful for a solo dev iterating quickly
against the frontend), and Pydantic validation for the job/profile schemas.

**Why one process instead of API + separate worker service:** A separate
task queue (e.g., Celery + Redis) would be more "correct" for production,
but it adds two more services, more RAM usage, and more operational
complexity for no real benefit at this scale — the MVP's scraping volume is
small (a handful of sources, polled every few hours). APScheduler running
in-process is simpler to run, debug, and reason about, and fits the 16GB RAM
constraint. This is explicitly a decision to revisit if the project grows
(see §8, Future Considerations).

**Single scheduler owner, no overlapping runs:** Exactly one backend
process instance owns the APScheduler instance for the whole deployment
(there is only one backend container in the MVP, so this is automatic, but
it is stated explicitly so it isn't broken by a careless scale-out later).
Every fetch — whether triggered by the scheduler or by a manual
"fetch now" API call — acquires a per-source run-lock (a simple "is there
already a running `SourceExecution` for this source?" check backed by the
database) before starting. If a run is already in progress for a source,
a new trigger for that same source is rejected/queued rather than started
concurrently, preventing duplicate concurrent scrapes of the same source.

### 3.3 Scheduler — APScheduler
**Role:** Triggers recurring jobs: fetch-new-postings per source, and
optionally periodic cleanup/re-scoring.

**Why APScheduler over cron or a dedicated workflow engine:** It runs inside
the FastAPI process (no extra container), is configured in plain Python, and
is more than sufficient for "run this fetch job every N hours." Cron would
require shelling out from the container and managing a separate entrypoint;
a workflow engine (Airflow, Prefect) would be large overkill for a handful
of periodic jobs on a personal tool.

### 3.4 Scraping/Fetching — Playwright
**Role:** Fetches job postings from sources that don't expose a usable
public API or RSS feed, by rendering the page and extracting structured data
from the DOM.

**Why Playwright over requests/BeautifulSoup alone:** Many modern career
pages are JS-rendered, so a plain HTTP fetch returns an empty shell.
Playwright gives a real (headless) browser context when needed. It is used
**only** as a fallback — sources with a public API or RSS feed use plain
HTTP calls first, since those are cheaper (in CPU/RAM) and more stable than
browser automation. This also directly supports the "no unauthorized
scraping" constraint: Playwright is pointed only at public, unauthenticated
pages that explicitly allow automated access per their robots.txt/ToS; it is
never used to log in, bypass a paywall, or defeat anti-bot protections.

**Resource note:** Headless Chromium is relatively heavy. To respect the
16GB RAM constraint, Playwright jobs run sequentially (not in parallel
browser contexts), are scoped to a small, explicit source list, and are
closed immediately after each scrape rather than kept warm.

**Independent of AI:** Playwright and AI enrichment (§3.7) are unrelated
dependencies. Playwright is adopted per-source, only when that specific
source has no usable API/RSS feed and has been manually verified as
permitting automated access. A deployment with zero Playwright sources and
a deployment with zero AI configuration are both fully valid — neither
feature requires the other.

### 3.5 Database — PostgreSQL
**Role:** Stores job postings, user profile/resume data, source
configuration, and application tracking status.

**Why Postgres over SQLite or a NoSQL store:** The data is relational by
nature (jobs ↔ sources ↔ status history ↔ user profile) and benefits from
real constraints, indexing, and full-text search (Postgres's built-in
`tsvector` support covers MVP search needs without adding a search engine
like Elasticsearch). Postgres is free, runs easily in Docker Compose with a
small memory footprint when tuned for a single-user workload, and is a
transferable, portfolio-relevant skill compared to SQLite. SQLite was
considered for even lower resource usage, but Postgres was chosen because
the project is explicitly also a learning vehicle, and because running
Postgres via Docker Compose has no real downside at this scale.

### 3.6 Containerization — Docker Compose
**Role:** Orchestrates frontend, backend, and database as a single local
stack with one command.

**Why Docker Compose over running services natively:** Guarantees the
project is reproducible on any machine the user moves to, isolates the
Postgres instance from any other local Postgres installs, and matches the
"must run locally, no paid infra" constraint cleanly — `docker compose up`
is the entire deployment story for the MVP. Kubernetes or any multi-host
orchestration is explicitly out of scope; it would solve problems (scaling,
multi-node scheduling) this project doesn't have.

### 3.7 AI Features — Groq (Free Tier)
**Role:** Optional job-summary generation and resume-to-job fit assessment;
optional cover-letter outline drafting.

**Why Groq:** It's free-tier accessible, fast (low latency matters for a
responsive dashboard), and requires no local GPU/RAM budget — running a
local LLM was explicitly rejected given the 16GB RAM constraint and the
need to keep the rest of the stack (Node, Python, Postgres, Playwright)
running concurrently. All AI calls are:
- **Optional**: the app must work with the key unset, falling back to
  rule-based filtering.
- **Grounded**: prompts are constructed only from the user's own structured
  profile/resume data and the scraped job description — never asked to
  invent experience, which directly satisfies the "no fabricated
  qualifications" constraint.
- **User-reviewed**: any AI-drafted content (cover letter outline, fit
  rationale) is presented for the user to read and edit, never sent or
  auto-submitted anywhere.

## 4. Data Flow (Primary Path)

1. APScheduler triggers a source's fetch job on its configured interval.
2. The fetcher (API/RSS client or Playwright scraper, depending on source
   type) retrieves raw postings.
3. Raw postings are normalized into the shared `Job` schema and
   deduplicated against existing rows via a database unique constraint on
   `(source_id, external_id)` (falling back to a `(source_id, url_hash)`
   unique constraint when a source has no stable external ID). An insert
   that collides with the constraint is treated as "already known": the
   existing row's `last_seen_at` is updated rather than creating a
   duplicate.
4. New jobs are scored against the user's profile using rule-based matching
   (keyword/location/seniority).
5. If a Groq key is configured, the top-scoring new jobs are enriched
   asynchronously with an AI summary and fit rationale (rate-limited to
   stay within free-tier limits).
6. The frontend polls/fetches the FastAPI REST API to display jobs, filtered
   and sorted by score/status/search terms.
7. The user reviews a job, optionally requests/edits an AI cover-letter
   outline, applies externally on the real job site, and manually updates
   the job's status in JobPilot AI.

## 5. Data Model (Conceptual, MVP)

- **Profile**: single-row (single-user MVP) — skills, target roles,
  locations, seniority, resume text/structured fields.
- **Source**: name, type (`api` | `rss` | `playwright`), base URL/config,
  poll interval, enabled flag.
- **Job**: source_id, external_id/url, title, company, location,
  description, `posted_at` (when the employer published it, if known from
  source data), `discovered_at` (when JobPilot AI first inserted the row),
  `last_seen_at` (updated every time a subsequent fetch encounters this same
  job again — lets the system detect postings that have disappeared from a
  source without deleting history), raw_score, ai_summary (nullable),
  ai_fit_rationale (nullable). Unique constraint on `(source_id,
  external_id)` / `(source_id, url_hash)` enforces dedup at the database
  level, not just in application code.
- **JobStatus**: job_id, status (`discovered`|`shortlisted`|`applied`|
  `interviewing`|`rejected`|`offer`), notes, updated_at (append-only history
  optional, simple current-state column sufficient for MVP).
- **DiscoveryRun**: id, triggered_by (`scheduler`|`manual`), started_at,
  finished_at (nullable while running), status (`running`|`succeeded`|
  `failed`). Represents one overall discovery cycle, which may fan out to
  multiple sources.
- **SourceExecution**: id, discovery_run_id, source_id, started_at,
  finished_at (nullable while running), status (`running`|`succeeded`|
  `failed`), new_job_count, error_message (nullable). One row per
  source per run; the "is a `SourceExecution` for this source already
  `running`?" check is the run-lock that prevents overlapping scheduled and
  manual fetches for the same source (§3.2).

A full schema with types and migrations will be defined when implementation
begins (see `IMPLEMENTATION_ROADMAP.md`); this section is intentionally
conceptual.

## 6. Security & Compliance Boundaries

These map directly to the project's constraints and are architectural rules,
not just guidelines:

- Only sources explicitly reviewed for robots.txt/ToS compliance may be
  added to the `Source` table; this is a manual review step before adding
  any new source, not an automated check.
- No source configuration stores credentials for third-party sites; the
  system never authenticates as the user on an external job site.
- Playwright contexts only navigate to public listing/detail pages — no form
  submission flows are implemented.
- AI prompt construction is centralized in one module so that "never invent
  qualifications" can be enforced/reviewed in one place rather than scattered
  across call sites.

## 7. Resource Budget (Intel MacBook, 16GB RAM)

Rough per-service RAM targets when idle / during a scrape cycle, to keep the
whole stack comfortably under budget alongside a browser and IDE:

| Service | Idle | Peak (during scrape) |
|---|---|---|
| Postgres | ~100MB | ~150MB |
| FastAPI + APScheduler | ~150MB | ~300MB |
| Playwright (headless Chromium, one context at a time) | 0 (closed) | ~300–500MB |
| Next.js (dev or prod) | ~150MB | ~200MB |

Keeping Playwright single-context and closing it between runs (rather than
pooling browser instances) is the main lever for staying within budget.

## 8. Future Considerations (Explicitly Out of MVP Scope)

Documented here so they aren't silently designed-in prematurely:

- Moving scheduled jobs to a dedicated task queue (Celery/RQ + Redis) if
  source count or scrape frequency grows enough that in-process APScheduler
  becomes a bottleneck.
- Multi-user support (would require auth, per-user data isolation).
- A browser extension or email-ingestion path for additional discovery
  sources.
- Vector search / embeddings for semantic job-profile matching, as an
  upgrade over keyword-based rule scoring.
- Local LLM inference (e.g., via Ollama) as a fallback if Groq's free tier
  becomes insufficient — rejected for MVP due to the RAM constraint.

## 9. As-Built Additions (Phases 5–8)

Components added after the sections above were written, kept consistent
with the same principles (rule-based before AI, nothing fabricated, nothing
automated without user action):

- **`app/applications/`** — `JobApplication`/`ApplicationStatusHistory`/
  `ApplicationNote` tables; one application per job enforced by a unique
  constraint on `job_applications.job_id`, not just application logic.
- **`app/sources/ashby.py`, `app/sources/smartrecruiters.py`** — two more
  source adapters, both using the providers' own public, unauthenticated
  posting APIs (confirmed by direct testing, not assumed from docs alone).
- **`app/discovery/duplicates.py`** — a conservative, exact-match (case/
  whitespace-insensitive title+company) cross-source duplicate flag; never
  excludes a posting, only flags it, to avoid false-positive merges.
- **`app/discovery/retry.py`** — exponential-backoff retry wrapper around
  each source's fetch, limited to transient failures (timeout, connect
  error, 429, 5xx); anything else (404, malformed shape) fails fast.
- **`app/matching/skill_synonyms.py`, `extraction.py`, `quality.py`,
  `requirements_service.py`** — skill-synonym-aware matching, best-effort
  structured requirement extraction (years of experience, education,
  salary, sponsorship, deadline — all regex-based over free text, all
  nullable), and quality warnings (unpaid internship, payment-request/scam
  signals, missing company, URL-shortener apply links). Stored on a new
  `job_requirements` table, one row per job, computed once at discovery
  time (not per-candidate).
- **`app/notifications/`** — optional SMTP email digest (stdlib `smtplib`,
  no new dependency), gated by a score threshold and a minimum interval
  between digests; a `Job.notified_at` column prevents ever notifying about
  the same job twice.
- **`app/analytics/`** — a single aggregation endpoint
  (`GET /analytics/overview`) computing every figure live from the
  database, with an optional date-range filter.
- **CORS tightened** from `allow_origins=["*"]` to the frontend's own
  configured origin (`CORS_ALLOWED_ORIGINS`), since this backend has no
  authentication of its own and CORS is the only thing limiting which
  browser pages may call it.
