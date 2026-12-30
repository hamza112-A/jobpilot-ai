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

Pakistani software-company career-page investigation (a later review,
prompted by the explicit instruction to prioritize Islamabad/
Rawalpindi/Lahore software companies directly, not just global remote
boards and job-alert aggregators):
- No Pakistani software company checked (Arbisoft, 10Pearls, Folio3,
  VentureDive, Devsinc, Systems Limited, NETSOL, SadaPay, NayaPay,
  Bykea, PostEx and others) was found on Greenhouse, Lever, Ashby or
  SmartRecruiters - the four ATS platforms this project already has
  adapters for - so none could be added as a zero-new-code
  CONFIGURED_SOURCES entry the way the companies above were.
- Taraki.co (jobs.taraki.co): a real, Lahore-based, multi-company
  Pakistani job board - clients include Bykea, Arbisoft and PostEx
  among ~2,700 live postings at review time. robots.txt is fully open
  (`Allow: /`) with a public sitemap listing every individual job
  page, and those pages (verified live) carry proper schema.org
  JobPosting JSON-LD - this project's existing manual-import feature
  (app.imports.fetcher) already extracts from them correctly with no
  new code. NOT added as an automated discovery source: its own search/
  listing page is client-rendered against an undocumented backend
  call, and reverse-engineering that would repeat exactly the kind of
  undocumented-endpoint access this project already ruled out for
  Rozee.pk's mobile API; scraping all ~2,700 individual pages every
  run was also judged disproportionate for one source. Importable one
  URL at a time via manual import, which is the realistic path here.
- SadaPay's own careers section (sadapay.pk/jobs-listing/...) is real
  and current (confirmed live postings including "Full Stack Product
  Engineer" and "Data Engineer" in Islamabad/Karachi/Lahore), robots.txt
  is fully open with a sitemap, but the pages are a Webflow CMS site
  with neither JobPosting JSON-LD nor Open Graph tags - manual import
  still works for these, but falls back to the "fill in by hand" path
  rather than auto-extracting.
- 10Pearls and VentureDive both host their listings on JazzHR's shared
  `applytojob.com` domain. Its robots.txt blocks only a handful of
  aggressive SEO bots and one internal path (`/cb`); individual
  postings carry `application/ld+json`, but typed as Organization, not
  JobPosting - no structured job data to extract, same "fill in by
  hand" outcome as SadaPay.
- Net result: no additional CONFIGURED_SOURCES entry came out of this
  investigation (no company found uses a supported ATS, and no
  general-purpose scraper was built, consistent with this project's
  standing exclusion of HTML scraping/Playwright) - but it did turn up
  three more real, legitimate, permitted places the existing manual-
  import feature already works against, which is the realistic
  integration path this project's own instructions asked for when a
  direct API/feed isn't available.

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
