# JobPilot AI

A free, local-first job search assistant for a fresh graduate: it discovers
real job postings from a handful of legitimate sources, scores them against
your own profile with a rule-based matcher (optionally backed by a free-tier
Groq LLM call), and lets you track your own applications through their
lifecycle. Nothing here applies to a job automatically, invents a
qualification you don't have, or requires a paid service to run.

See `docs/PRODUCT_REQUIREMENTS.md`, `docs/SYSTEM_ARCHITECTURE.md` and
`docs/IMPLEMENTATION_ROADMAP.md` for the fuller design rationale.

## Prerequisites

- Docker and Docker Compose (that's the only hard requirement — no local
  Python/Node install is needed to run the app).
- Optional, both free-tier: a [Groq](https://console.groq.com) API key for AI
  job evaluation, and an SMTP account (e.g. Gmail with an app password) for
  email notifications. The app is fully functional without either.

## Quick start

```bash
cp .env.example .env
docker compose up -d --build
```

- Frontend: http://localhost:3000
- Backend API: http://localhost:8000 (interactive docs at `/docs`)
- Postgres: localhost:5432 (credentials from `.env`)

The backend does **not** run Alembic migrations automatically on startup —
run them explicitly after bringing the stack up (see below). The scheduler
kicks off an initial discovery run shortly after startup if one hasn't run
recently (`RUN_DISCOVERY_ON_STARTUP`).

## Running database migrations

Migrations are not run automatically by the container entrypoint, so after
pulling new code (or on first setup) run:

```bash
docker compose exec backend alembic upgrade head
```

To create a new migration after changing `backend/app/models.py`:

```bash
docker compose exec backend alembic revision --autogenerate -m "Describe the change"
docker compose cp backend:/app/alembic/versions/<new_file>.py backend/alembic/versions/
# review the generated file, then:
docker compose exec backend alembic upgrade head
```

## Running tests

```bash
docker compose exec backend pytest -q
docker compose exec frontend npx tsc --noEmit
```

Backend tests run against a separate `<db>_test` database on the same
Postgres server (created automatically) — they never touch your dev data.

## Environment variables

All variables live in `.env` (copied from `.env.example`, which documents
each one inline). The main groups:

- **Postgres / ports** — `POSTGRES_*`, `BACKEND_PORT`, `FRONTEND_PORT`.
- **Scheduler** — `SCHEDULER_ENABLED`, `DISCOVERY_INTERVAL_HOURS`,
  `RUN_DISCOVERY_ON_STARTUP`.
- **CORS** — `CORS_ALLOWED_ORIGINS`: the only origin allowed to call the
  backend from a browser. Update this if you change `FRONTEND_PORT` or serve
  the frontend from somewhere other than `localhost`.
- **Groq AI evaluation** (optional) — `GROQ_API_KEY` unset disables it
  entirely; rule-based matching always works regardless. See
  `GROQ_MODEL`, `GROQ_TIMEOUT_SECONDS`, `GROQ_EVALUATION_SCORE_THRESHOLD`
  (only offers AI evaluation on jobs that already score reasonably well, to
  conserve free-tier limits), and `GROQ_MIN_INTERVAL_SECONDS` (a
  client-side throttle between calls).
- **Email notifications** (optional) — `NOTIFICATIONS_ENABLED=false` by
  default. Set it to `true` and fill in `SMTP_HOST`/`SMTP_PORT`/
  `SMTP_USERNAME`/`SMTP_PASSWORD`/`NOTIFICATION_FROM_ADDRESS`/
  `NOTIFICATION_TO_ADDRESS` to get a digest email whenever a new job scores
  at or above `NOTIFICATION_SCORE_THRESHOLD`. `NOTIFICATION_MIN_INTERVAL_HOURS`
  controls how often a digest can be sent at most (`0` = as soon as a match
  appears, `24` = at most daily, `168` = at most weekly).

## Configuring job sources

Sources are configured in code (`backend/app/sources/config.py`), not
hardcoded into the fetch logic — each entry is `{name, provider, identifier}`
and the `provider` maps to an adapter in `backend/app/sources/registry.py`.
Currently configured: Greenhouse (GitLab, Coinbase, Airtable), Lever
(AngelList), Himalayas, Jobicy, We Work Remotely, Ashby (Ramp, Linear,
OpenAI, Notion) and SmartRecruiters. To add another company on an already-
supported ATS, add an entry to `CONFIGURED_SOURCES` with that company's
board identifier — no new adapter code needed. See the "Source coverage"
section of the project's phase completion report (or `config.py`'s own
docstring) for which other platforms were investigated and why they were
not integrated (no public API/RSS found, or no official permission to
aggregate from it).

## Candidate profile, matching and AI evaluation

Fill in your profile at `/profile` in the frontend (skills, preferred roles,
locations, seniority, remote preference, education/experience/projects).
Every discovered job is scored against it immediately by the rule-based
matcher (0-100, four weighted dimensions — see `backend/app/matching/`).
Adjust the weights at `/profile` → matching weights, or via
`PUT /matching/weights`. With `GROQ_API_KEY` set, an "Evaluate with AI"
button appears on jobs that pass the score threshold, for a second,
independent LLM-based assessment — it never overrides the rule-based score.

## Application tracking

Save any job from the main list to start tracking it (`/applications`).
Update its status, dates (applied/deadline/interview/assessment) and notes
there; a full status-change history is kept automatically. Export everything
to CSV from that page ("Export CSV"), or via `GET /applications/export.csv`.

## Analytics

`/analytics` shows live counts (jobs discovered, by source, by remote
eligibility, by score range, over time) and application funnel conversion
rates, with an optional date range filter — all computed from real database
rows, never estimated.

## Backing up and restoring the database

Backup (while the stack is running):

```bash
docker compose exec -T db pg_dump -U jobpilot -d jobpilot > backup.sql
```

Restore into a fresh database (this overwrites existing data — stop and
confirm before running against data you want to keep):

```bash
docker compose exec -T db psql -U jobpilot -d jobpilot < backup.sql
```

## Known limitations

- No Pakistani job board (Rozee.pk, Mustakbil.com, BrightSpyre, the National
  Job Portal) exposes a public API or RSS feed, so none of them are
  integrated — scraping them without permission would violate this
  project's own constraints. This is a real coverage gap, not an oversight.
- SmartRecruiters-sourced jobs have no stored description (avoiding an extra
  HTTP request per posting to stay within the project's resource budget), so
  skill-matching text for those jobs is based on the title only.
- The discovery freshness filter (jobs posted in roughly the last week) is,
  in practice, the main reason few or no jobs currently pass filtering from
  some sources — many real postings (especially internships) stay listed for
  months past their original post date. This is a tuning tradeoff, not a
  broken pipeline; see the project's phase completion report for detail.
- Desktop/browser push notifications are not implemented (this
  architecture has no persistent client connection to push through) — only
  optional email digests are available.
- Structured requirement extraction (years of experience, salary, education,
  etc.) is regex-based over free text, not a language model, so it's
  best-effort and conservative by design: it would rather miss a value than
  report a wrong one.
