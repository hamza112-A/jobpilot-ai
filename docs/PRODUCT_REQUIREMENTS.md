# JobPilot AI — Product Requirements Document

## 1. Overview

JobPilot AI is a free, locally-run job search automation platform built as a
learning and portfolio project. It helps a fresh graduate discover, filter,
analyze, and track job opportunities without paying for infrastructure or
APIs, and without crossing into unauthorized scraping or auto-submission of
applications.

The project is deliberately scoped as an MVP: a small set of features done
well, built on a stack that is realistic to run on a single developer's
laptop.

## 2. Problem Statement

A fresh graduate searching for jobs today faces three recurring problems:

1. **Discovery is fragmented.** Relevant postings are spread across many job
   boards and company career pages, and manually checking each one is slow
   and repetitive.
2. **Filtering is manual and inconsistent.** Deciding which postings are
   worth a closer look (role fit, seniority, location, tech stack) is done by
   eye, every time, with no memory of past judgments.
3. **Tracking is an afterthought.** Without a system, it's easy to lose track
   of what was applied to, what's pending, and what needs a follow-up.

JobPilot AI addresses this by automating discovery and filtering on a
schedule, using AI to help analyze fit, and giving the user a simple
dashboard to track everything — while keeping the human in control of every
outgoing application.

## 3. Goals

- Automatically collect job postings from a small set of configured sources
  on a recurring schedule.
- Filter and rank postings by relevance to a user-defined profile (skills,
  target roles, location preferences, seniority).
- Use AI (optional, free-tier) to summarize postings and assess fit against
  the user's resume/profile.
- Give the user a dashboard to review, save, discard, and track the status
  of opportunities (discovered → reviewing → applied → interviewing →
  rejected/offer).
- Run entirely on local infrastructure (Docker Compose) with no mandatory
  paid service.

## 4. Non-Goals (MVP)

- No automatic submission of job applications. The user always manually
  applies; JobPilot AI prepares and surfaces information only.
- No scraping of sites that disallow it (robots.txt / ToS violations), and no
  bypassing of authentication, CAPTCHAs, or anti-bot measures.
- No multi-user / SaaS features (accounts, billing, teams). Single local
  user only.
- No mobile app. Web UI only, optimized for desktop use.
- No guaranteed data freshness SLA — this is a personal tool run on a
  schedule the user controls, not a production crawler.

## 5. Constraints

These constraints shape every later design decision (see
`SYSTEM_ARCHITECTURE.md`):

| Constraint | Implication |
|---|---|
| No paid infrastructure or mandatory paid APIs | Self-hosted Postgres, no managed cloud services, AI features must degrade gracefully without a key |
| Must run locally | Docker Compose, no cloud deployment target for MVP |
| No unauthorized scraping / auth bypass | Only sources with permissive robots.txt or public APIs; no login-walled scraping |
| No auto-submission | Application tracking is a logging/kanban feature, not an automation feature |
| No fabricated AI content | AI-generated summaries/cover-letter drafts must be clearly derived from the user's real resume data, with the user reviewing before use |
| Low resource usage (Intel MacBook, 16GB RAM) | Lightweight services, no local LLM inference, Playwright used sparingly and headless, Groq free tier (hosted) for any AI calls |

## 6. Target User

A single persona for MVP: **a fresh graduate actively job-hunting**, who is
comfortable running `docker compose up` and wants a personal tool rather than
a product. Technical sophistication is assumed (this is also a portfolio
piece demonstrating full-stack + automation skills).

## 7. Core Features (MVP Scope)

### 7.1 Source Configuration
- User defines a small set of job sources to monitor (e.g., specific company
  career pages, or job boards with public RSS/API feeds).
- Each source has a scraping/fetch strategy (API call, RSS parse, or
  Playwright-based page read) and a polling interval.

### 7.2 Automated Discovery
- APScheduler runs fetch jobs on a defined schedule (e.g., every few hours).
- New postings are parsed into a normalized schema (title, company,
  location, description, URL, posted date, source).
- Duplicate detection prevents the same posting from being re-added across
  runs.

### 7.3 Profile-Based Filtering
- User maintains a profile: target roles/keywords, must-have/nice-to-have
  skills, location preference (remote/hybrid/onsite + city), seniority
  level.
- Each new posting is scored against the profile using simple rule-based
  matching (keyword overlap, location match, seniority heuristics) in the
  MVP, with optional AI-assisted scoring as an enhancement.

### 7.4 AI-Assisted Analysis (Optional, Groq Free Tier)
- If a Groq API key is configured, the system can:
  - Summarize a long job description into key points.
  - Produce a fit assessment ("why this matches / doesn't match your
    profile") grounded only in the user's actual resume/profile data.
  - Draft an optional cover-letter outline for a selected job, which the
    user edits and reviews before use — never fabricating experience or
    qualifications not present in the user's profile.
- If no API key is set, the app functions fully using rule-based filtering
  only. AI is an enhancement, not a dependency.

### 7.5 Tracking Dashboard
- Kanban-style or list view of jobs by status: `Discovered`, `Shortlisted`,
  `Applied`, `Interviewing`, `Rejected`, `Offer`.
- User manually moves jobs between statuses as they act on them outside the
  tool (the tool never submits applications itself).
- Notes field per job for the user's own observations.

### 7.6 Search & Filter UI
- Basic search/filter over collected postings by keyword, company,
  location, status, and date discovered.

## 8. Success Criteria (MVP)

- The system can run unattended via `docker compose up` and periodically
  pull in new postings without manual intervention.
- A user can configure their profile once and see postings ranked/filtered
  sensibly without AI (rule-based path works standalone).
- With a Groq key configured, AI summaries and fit assessments are visibly
  useful and clearly traceable to real resume content.
- No feature in the MVP submits an application or interacts with a job site
  in a way that requires login credentials or bypasses access controls.
- The whole stack runs comfortably on a 16GB RAM Intel MacBook alongside
  normal daily use (browser, IDE).

## 9. Risks & Open Questions

- **Source fragility**: job board HTML/structure changes will break scrapers
  over time; this is accepted as a maintenance cost of the MVP, not solved
  up front.
- **Legal/ToS boundaries per source**: each source must be vetted
  individually for robots.txt and ToS compliance before being added — this
  is a manual, ongoing responsibility of the user/maintainer, not something
  the system enforces automatically.
- **AI cost/availability**: Groq's free tier has rate limits; the system
  must queue/throttle AI calls and fail gracefully (fall back to rule-based
  results) when limits are hit.
- **Resume parsing fidelity**: how structured the user's profile/resume
  input needs to be is still open — MVP will likely use a manually filled
  structured form rather than parsing an uploaded resume file, to avoid
  extraction errors feeding into AI prompts.

## 10. Implementation Status (as built)

This section records what was actually delivered, against the goals above.
The phase numbers here are the ones used during implementation and don't
map one-to-one onto `IMPLEMENTATION_ROADMAP.md`'s original phase numbers,
since the plan evolved once real source/API research happened.

- **Discovery (Goal 1):** Delivered. Sources: Greenhouse (GitLab, Coinbase,
  Airtable), Lever (AngelList), Himalayas, Jobicy, We Work Remotely, Ashby
  (Ramp, Linear, OpenAI, Notion), SmartRecruiters. Automated via APScheduler.
  No Pakistani board (Rozee.pk, Mustakbil.com, BrightSpyre, National Job
  Portal) exposes a public API/RSS, so none are integrated — a real
  coverage gap, documented rather than worked around with unauthorized
  scraping.
- **Filtering/ranking (Goal 2):** Delivered as a four-dimension rule-based
  scorer (skills incl. synonyms, role/seniority, location/remote
  eligibility, entry-level suitability), fully configurable weights, run
  with no AI dependency.
- **AI enrichment (Goal 3):** Delivered, optional, via Groq. Caching,
  timeout/rate-limit handling, prompt-injection-resistant framing, token
  truncation, and a client-side call-rate throttle are all in place. Falls
  back to "unavailable" rather than blocking rule-based results, exactly as
  required.
- **Application tracking:** Delivered — full status lifecycle, notes,
  status history, dashboard stats, CSV export.
- **Notifications and analytics:** Delivered as optional, free (SMTP email)
  notifications and a live analytics/conversion-rate view; desktop/browser
  push notifications were investigated and are not implemented (no
  persistent client connection in this architecture to push through).
- **Known, honestly-documented limitations:** the discovery freshness
  window (jobs posted in roughly the last week) is, in practice, the
  biggest limiter on how many jobs are ultimately shown — bigger than
  source coverage. SmartRecruiters jobs have no stored description. Several
  Phase 7-style quality checks ("unrealistic salary", "inconsistent
  description") were deliberately not implemented, since a keyword
  heuristic can't do them without a real risk of false accusations.
