# JobPilot AI — Implementation Roadmap

## 1. Purpose

This roadmap breaks the MVP (defined in `PRODUCT_REQUIREMENTS.md`, built on
the architecture in `SYSTEM_ARCHITECTURE.md`) into sequential phases. Each
phase produces something runnable and testable before moving to the next —
there is no "big bang" integration step. No application code is written
until this roadmap is reviewed and the user begins implementation
separately.

## 2. Guiding Principles for Sequencing

- **Bottom-up for infra, top-down for features.** Get Docker Compose and the
  database running first, then build the thinnest possible vertical slice
  (one source → one job type → one dashboard view) before widening.
- **Rule-based before AI.** Every AI-dependent feature must have a working
  non-AI path first, so AI stays an enhancement, never a dependency, per the
  "no mandatory paid APIs" constraint.
- **One source before many.** Prove the fetch → normalize → dedupe →
  display pipeline end-to-end with a single well-behaved source (e.g., a
  job board with a public API or RSS feed) before adding Playwright-based
  sources, which are inherently more fragile.
- **Manual status tracking before any automation of it.** Application
  tracking is a logging feature throughout the MVP; it is never automated,
  consistent with the "no auto-submission" constraint.

## 3. Phase Breakdown

### Phase 0 — Project Scaffolding
**Goal:** Empty-but-running stack.
- Initialize repo structure: `frontend/` (Next.js + TS + Tailwind),
  `backend/` (FastAPI + Python), `docs/` (this folder).
- `docker-compose.yml` wiring Postgres, backend, frontend with env-based
  config (no secrets committed).
- Backend: health-check endpoint (`GET /health`) hitting Postgres.
- Frontend: default Next.js page calling the health-check endpoint to
  confirm connectivity.
- **Exit criteria:** `docker compose up` brings up all three services; the
  frontend page shows a successful backend+DB health check.

### Phase 1 — Data Model & Profile
**Goal:** Users can define who they are and what they're looking for.
- Define Postgres schema/migrations for `Profile`, `Source`, `Job`,
  `JobStatus` (see architecture doc §5), using a migration tool (e.g.,
  Alembic) from the start so schema changes stay reviewable.
- Backend CRUD endpoints for `Profile` (single-row, single-user).
- Frontend: a profile form (skills, target roles, locations, seniority,
  resume text) that persists via the API.
- **Exit criteria:** Profile data entered in the UI survives a container
  restart (i.e., is actually in Postgres, not just local state).

### Phase 2 — First Source, Manual Trigger
**Goal:** Prove the fetch → normalize → dedupe → store pipeline with one
source, triggered manually (no scheduler yet) to simplify debugging.
- Pick one source with a public API or RSS feed (no Playwright yet) that is
  confirmed compliant with its robots.txt/ToS.
- Backend: fetcher module for that source → normalizer → dedupe logic →
  insert into `Job` table.
- Backend endpoint: `POST /sources/{id}/fetch-now` to trigger manually.
- Frontend: a basic job list view (no filtering/scoring yet) and a button to
  trigger the manual fetch.
- **Exit criteria:** Clicking "fetch now" populates real jobs from the
  source into the list, and re-running it doesn't create duplicates.

### Phase 3 — Scheduling
**Goal:** Automate what Phase 2 proved manually.
- Wire APScheduler into the FastAPI app lifecycle, reading each `Source`'s
  poll interval from the database.
- Add start/stop/status visibility for scheduled jobs (at least via logs;
  a UI indicator is a nice-to-have, not required for exit).
- **Exit criteria:** Leaving the stack running results in new postings
  appearing without any manual trigger, on the configured interval.

### Phase 4 — Rule-Based Filtering & Scoring
**Goal:** Jobs are ranked by relevance to the user's profile without any AI
involved, establishing the non-AI baseline required by the constraints.
- Implement keyword/location/seniority scoring against the `Profile`.
- Store/display a `raw_score` per job; sort/filter the job list by it.
- Frontend: search and filter UI (keyword, company, location, status,
  date).
- **Exit criteria:** With a filled-in profile and real fetched jobs, the
  ranked list is visibly sensible (manually spot-checked against a few
  jobs the user already knows are/aren't a fit).

### Phase 5 — Application Tracking
**Goal:** The kanban/status-tracking feature, fully manual.
- Implement `JobStatus` transitions (`discovered → shortlisted → applied →
  interviewing → rejected/offer`) with a notes field.
- Frontend: kanban or list view with drag/dropdown status changes.
- **Exit criteria:** A user can move a job through every status and add
  notes, with state persisted correctly across reloads.

### Phase 6 — Second Source via Playwright
**Goal:** Prove the fallback scraping path on a source without a usable
API/RSS feed, and confirm the resource budget holds.
- Pick one additional, robots.txt/ToS-compliant source requiring
  Playwright.
- Implement a single-context, sequential Playwright fetch job (per
  architecture §3.4 — no parallel browser contexts).
- Monitor RAM usage during a scrape cycle against the budget in
  architecture §7.
- **Exit criteria:** The Playwright source produces correctly normalized
  jobs, deduped against the existing table, and peak RAM stays within the
  documented budget on the target machine.

### Phase 7 — Optional AI Enrichment (Groq)
**Goal:** Layer AI on top of the already-working rule-based system, fully
optional.
- Backend: Groq client module, configured via an optional env var; all
  calls fail gracefully (log + skip) if the key is absent or a rate limit
  is hit.
- Prompt construction centralized in one module (per architecture §6),
  taking only the user's real profile/resume fields and the scraped job
  description as input — explicitly instructed not to invent or assume
  unstated qualifications.
- Features: job summary, fit rationale, optional cover-letter outline.
- Frontend: display AI summary/fit rationale on the job detail view when
  present; show a clear "AI not configured" state otherwise rather than an
  error.
- **Exit criteria:** With no Groq key set, the app behaves identically to
  Phase 4/5 (no errors, no broken UI). With a key set, enrichment appears
  for new jobs without blocking the rest of the pipeline if a call fails or
  is rate-limited.

### Phase 8 — Polish & Hardening
**Goal:** MVP-complete, demo-ready.
- Basic error states and loading states throughout the frontend.
- Logging for scheduled jobs (success/failure/duration) visible to the
  user, at least via logs/console.
- README covering setup (`docker compose up`, required/optional env vars,
  how to add a new source) — written for a reader cloning the repo cold.
- Lightweight automated tests for: dedupe logic, rule-based scoring, and
  the AI-module's graceful-fallback behavior (these are the highest-risk
  silent-failure points).
- **Exit criteria:** A fresh clone of the repo, with only Docker installed
  and an optional Groq key, reaches a working dashboard with real data
  following only the README.

## 4. Dependencies Between Phases

```
Phase 0 (scaffolding)
   └─ Phase 1 (profile/data model)
         └─ Phase 2 (first source, manual)
               └─ Phase 3 (scheduling)
                     └─ Phase 4 (rule-based scoring)
                           ├─ Phase 5 (tracking) ─┐
                           └─ Phase 6 (2nd source) ┤
                                                    └─ Phase 7 (AI) 
                                                          └─ Phase 8 (polish)
```
Phases 5 and 6 can be done in either order or in parallel (they don't depend
on each other), but both should land before Phase 7, since AI enrichment is
most meaningfully tested once there's a realistic volume of jobs from
multiple sources and a tracking flow to view them in context.

## 5. Explicit Non-Goals for This Roadmap

Per the product requirements, the following are never phases in this
roadmap and should not be added without revisiting `PRODUCT_REQUIREMENTS.md`
first: automatic application submission, multi-user accounts, resume file
upload/parsing (profile is filled via structured form), mobile UI, or
deployment to any hosted environment beyond the user's own machine.

## 6. What Was Actually Built (Phase Numbers as Implemented)

Real implementation diverged from the phase numbering above once source
research (no Pakistani board has a public API; no Playwright source was
ultimately needed, since enough API/RSS-based sources existed) and later
direct instructions reordered the work. For the true record, matched
against this document's intent:

- **Phases 0–4** (scaffolding, data model/profile, first source, scheduling,
  rule-based scoring **and** optional Groq AI enrichment) were completed
  and verified before this roadmap's Phase 5–8 work began — AI enrichment
  (originally planned as Phase 7) was pulled forward into Phase 4, since it
  only ever layers on top of the rule-based scorer and testing it earlier
  surfaced caching/failure-handling issues sooner.
- **Phase 5 — Application Tracking**: built as originally scoped here:
  full status lifecycle, notes, history, dashboard. 161 backend tests
  passing at this point.
- **Phase 6 — Expanded Job Discovery** (not "second source via Playwright"
  as originally planned — no ToS-compliant Pakistani source needed it, and
  two more API-based sources, Ashby and SmartRecruiters, were found
  instead): added cross-source duplicate flagging, fetch retry/backoff, and
  expanded role/level keyword coverage.
- **Phase 7 — Smarter Job Intelligence** (not in this document's original
  numbering at all — added per later, more detailed instructions): skill
  synonyms, structured requirement extraction, quality warnings, Groq
  token/rate controls.
- **Phase 8 — Notifications, Analytics & Final Release**: optional email
  notifications, a live analytics view, CSV export, a CORS tightening pass,
  and this documentation update. 226 backend tests passing at completion.

See the project's final consolidated report (delivered alongside this
update) for full test results, live-verification notes, and an honest
readiness assessment — not reproduced here to avoid this document going
stale the next time code changes.
