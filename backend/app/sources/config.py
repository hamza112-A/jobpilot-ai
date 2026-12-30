"""Configured job sources for discovery.

Each entry maps to one JobSource row (created/updated the first time
discovery runs) and to the adapter used to fetch it. Every one of
these is a documented, unauthenticated, public API or RSS feed - none
of this is HTML scraping, and none touches a page that disallows
automated access. Every identifier below was verified live (via curl)
to return a real, current set of postings before being added here.

- Greenhouse, Lever, Ashby, SmartRecruiters: per-company job-board
  APIs, one `identifier` per company's board token/slug/company-id.
- Himalayas, Jobicy, We Work Remotely, Mustakbil: single global
  (or, for Mustakbil, country-scoped) multi-company feeds, not scoped
  to one employer. `identifier` is unused for these (kept only so
  every row fits the same JobSource schema) - by convention it's set
  to "feed".

Pakistani job-platform investigation (re-verified live for this
review - see app.sources.mustakbil's docstring for the one platform
that worked out):
- Mustakbil.com: ADDED. No documented developer API, but it publishes
  a real, publicly-linked RSS feed (rss.mustakbil.com/jobs-rss) not
  blocked by robots.txt - a genuine Pakistan-scoped feed of real
  postings in Lahore, Karachi, Islamabad, Rawalpindi and other PK
  cities.
- Rozee.pk: no official API/feed. Third-party scrapers exist, and one
  documents an undocumented internal endpoint used by Rozee's own
  mobile app (`mobapp.rozee.pk`) - deliberately not used here, since
  it's unauthorized/undocumented access to a non-public endpoint, not
  a sanctioned integration path.
- Indeed Pakistan: Indeed's old public Publisher API is confirmed
  retired; current APIs (Sponsored Jobs, Job Sync, Publisher JS
  Plugin) are partner-gated, not public, and nothing Pakistan-specific
  exists. Not added.
- BrightSpyre, Jobz.pk, National Job Portal (njp.gov.pk): no public
  API or RSS/Atom feed found for any of them (confirmed again live -
  BrightSpyre and Jobz.pk's own robots.txt files were fetched and
  reviewed directly: neither references a feed, sitemap, or developer
  page). All would require HTML scraping, out of scope while
  Playwright remains excluded. njp.gov.pk is a government portal whose
  only documented data-access path is emailing info@njp.gov.pk.
- See docs/PHASE_6_SOURCE_REPORT.md for the original Phase 2.5/6
  writeup these findings re-confirm and extend.
- Adzuna: has a free developer API but does not cover Pakistan as a
  market.
- Workable's public `apply.workable.com` job-board JSON is real and
  keyless, but is only documented/reverse-engineered by third parties,
  not Workable itself - unlike Ashby's explicitly-documented public
  posting API, there's no official statement that third-party
  aggregation is a permitted use, so it was left out rather than
  relying on undocumented behavior.
- LinkedIn/Indeed public job search and general web-search-based
  discovery: no free, documented, ToS-compliant API found for
  aggregating listings from either at third-party scale; both require
  a partner/publisher agreement this project doesn't have. Not added.

Investigated but not added (later review, prompted by a real zero-jobs
discovery run): ten more candidate companies believed to hire fully
remote, globally-distributed teams, checked live on the same
already-integrated Greenhouse/Lever adapters used above - Zapier,
Automattic, Buffer, Doist, Sourcegraph, ngrok and HashiCorp all 404 at
their guessed board token (no public board at that slug, or a
different one not identified); Elastic (298 postings), Mozilla (129)
and Upbound (6) do have public boards, but at the time checked, none
had a single posting that was both worldwide/Pakistan-eligible *and* a
matching software-engineering role - adding them would have padded the
fetched count without adding real candidate relevance, which this
project's own review explicitly ruled out ("do not add sources merely
to increase fetched counts"). remote.com's own board (ironically) had
zero open postings at check time. None of these ten were added.
Reliably finding more companies that are both genuinely
worldwide-remote AND currently have entry-level openings needs
deliberate, source-by-source research (e.g. a curated remote-first
company list, checked one board at a time) rather than guessing board
tokens - flagged here as real follow-up work, not done speculatively
in this pass. Himalayas/Jobicy's own page-depth was increased instead
(see their adapters) since that's confirmed, already-vetted supply.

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
    {"name": "Mustakbil", "provider": "mustakbil", "identifier": "feed"},
    # Phase 6 additions - all verified live via curl before being added.
    {"name": "Ramp", "provider": "ashby", "identifier": "ramp"},
    {"name": "Linear", "provider": "ashby", "identifier": "linear"},
    {"name": "OpenAI", "provider": "ashby", "identifier": "openai"},
    {"name": "Notion", "provider": "ashby", "identifier": "notion"},
    {"name": "SmartRecruiters", "provider": "smartrecruiters", "identifier": "smartrecruiters"},
]
