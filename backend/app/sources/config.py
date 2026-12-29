"""Configured job sources for discovery.

Each entry maps to one JobSource row (created/updated the first time
discovery runs) and to the adapter used to fetch it. Every one of
these is a documented, unauthenticated, public API or RSS feed - none
of this is HTML scraping, and none touches a page that disallows
automated access. Every identifier below was verified live (via curl)
to return a real, current set of postings before being added here.

- Greenhouse, Lever: per-company job-board APIs, one `identifier` per
  company's board token/slug.
- Himalayas, Jobicy, We Work Remotely: single global multi-company
  feeds, not scoped to one employer. `identifier` is unused for these
  (kept only so every row fits the same JobSource schema) - by
  convention it's set to "feed".

Investigated but not added (see PHASE_2_5 report): no Pakistan-specific
job board (Rozee.pk, Mustakbil, Jobz.pk) publishes a public API or RSS
feed; all three require HTML scraping, which is out of scope while
Playwright remains excluded. Adzuna has a free developer API but does
not cover Pakistan as a market.

This list is intentionally a plain Python list for the MVP; moving it
to an environment file or a DB-editable UI is future work (see
SYSTEM_ARCHITECTURE.md, "Future Considerations").
"""

CONFIGURED_SOURCES: list[dict[str, str]] = [
    {"name": "GitLab", "provider": "greenhouse", "identifier": "gitlab"},
    {"name": "Coinbase", "provider": "greenhouse", "identifier": "coinbase"},
    {"name": "Airtable", "provider": "greenhouse", "identifier": "airtable"},
    {"name": "AngelList", "provider": "lever", "identifier": "angellist"},
    {"name": "Himalayas", "provider": "himalayas", "identifier": "feed"},
    {"name": "Jobicy", "provider": "jobicy", "identifier": "feed"},
    {"name": "We Work Remotely", "provider": "weworkremotely", "identifier": "feed"},
]
