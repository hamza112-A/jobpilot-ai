import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.discovery import service as discovery_service
from app.discovery.eligibility import RemoteEligibility
from app.matching.service import get_or_create_weights
from app.models import DiscoveryRun, RunStatus, SourceExecution, TriggeredBy
from app.sources.base import RawJobPosting
from tests.fakes import FakeAsyncClient


class _FakeAdapter:
    def __init__(self, postings=None, error: Exception | None = None):
        self._postings = postings or []
        self._error = error

    async def fetch(self, client):
        if self._error is not None:
            raise self._error
        return self._postings


MATCHING_POSTING = RawJobPosting(
    external_id="ext-1",
    title="Software Engineering Intern",
    company="Acme",
    location="Remote",
    description="desc",
    url="https://example.test/jobs/1",
    posted_at=None,
    eligibility=RemoteEligibility.worldwide,
)
NON_MATCHING_POSTING = RawJobPosting(
    external_id="ext-2",
    title="Senior Sales Director",
    company="Acme",
    location="New York",
    description="desc",
    url="https://example.test/jobs/2",
    posted_at=None,
    eligibility=RemoteEligibility.region_restricted,
)

FAKE_SOURCE_CONFIG = [{"name": "Acme (Test)", "provider": "greenhouse", "identifier": "acme-test"}]


def _patch_single_source(monkeypatch, adapter: _FakeAdapter):
    monkeypatch.setattr(discovery_service, "CONFIGURED_SOURCES", FAKE_SOURCE_CONFIG)
    monkeypatch.setattr(discovery_service, "get_adapter", lambda provider, identifier, company_name: adapter)


def test_ensure_configured_sources_is_idempotent(db_session, monkeypatch):
    monkeypatch.setattr(discovery_service, "CONFIGURED_SOURCES", FAKE_SOURCE_CONFIG)

    first = discovery_service.ensure_configured_sources(db_session)
    second = discovery_service.ensure_configured_sources(db_session)

    assert len(first) == 1
    assert [s.id for s in first] == [s.id for s in second]


def test_run_discovery_creates_only_matching_jobs(db_session, monkeypatch):
    adapter = _FakeAdapter(postings=[MATCHING_POSTING, NON_MATCHING_POSTING])
    _patch_single_source(monkeypatch, adapter)

    result = asyncio.run(
        discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual)
    )

    assert result["status"] == "succeeded"
    assert len(result["sources"]) == 1
    source_result = result["sources"][0]
    assert source_result["fetched"] == 2
    assert source_result["matched"] == 1
    assert source_result["created"] == 1
    assert source_result["updated"] == 0
    # NON_MATCHING_POSTING's title has no role keyword, so that's the
    # rejection reason recorded, not region_restricted (classify_rejection
    # checks role before location, and only reports the first reason).
    assert source_result["rejected_role"] == 1
    assert source_result["rejected_level"] == 0
    assert source_result["rejected_location"] == 0

    execution = db_session.query(SourceExecution).one()
    assert execution.matched_count == 1
    assert execution.rejected_role_count == 1
    assert execution.rejected_level_count == 0
    assert execution.rejected_location_count == 0

    breakdown = execution.classification_breakdown
    assert breakdown["role_matched"] == 1
    assert breakdown["seniority"]["junior_title"] == 1
    assert breakdown["location"]
    assert len(breakdown["sample_rejected"]) == 1
    assert breakdown["sample_rejected"][0]["title"] == "Senior Sales Director"
    assert breakdown["sample_rejected"][0]["reason"] == "no_role_match"


def test_run_discovery_rerun_updates_instead_of_duplicating(db_session, monkeypatch):
    adapter = _FakeAdapter(postings=[MATCHING_POSTING])
    _patch_single_source(monkeypatch, adapter)

    first = asyncio.run(
        discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual)
    )
    second = asyncio.run(
        discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual)
    )

    assert first["sources"][0]["created"] == 1
    assert second["sources"][0]["created"] == 0
    assert second["sources"][0]["updated"] == 1

    jobs = db_session.query(discovery_service.Job).all()
    assert len(jobs) == 1  # no duplicate row


def test_run_discovery_preserves_known_posted_at_and_fills_unknown(db_session, monkeypatch):
    original_date = datetime.now(timezone.utc) - timedelta(days=1)
    dated_posting = RawJobPosting(
        external_id="ext-3",
        title="Junior Full Stack Developer",
        company="Acme",
        location="Islamabad",
        description="desc",
        url="https://example.test/jobs/3",
        posted_at=None,  # unknown on first discovery
        eligibility=RemoteEligibility.pakistan_eligible,
    )
    adapter = _FakeAdapter(postings=[dated_posting])
    _patch_single_source(monkeypatch, adapter)

    asyncio.run(discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual))
    job = db_session.query(discovery_service.Job).filter_by(external_id="ext-3").one()
    assert job.posted_at is None

    # Second fetch now reports a date (source backfilled it) - this
    # should fill the previously-unknown posted_at ...
    dated_posting_with_date = RawJobPosting(
        external_id="ext-3",
        title="Junior Full Stack Developer (updated)",
        company="Acme",
        location="Islamabad",
        description="desc",
        url="https://example.test/jobs/3",
        posted_at=original_date,
        eligibility=RemoteEligibility.pakistan_eligible,
    )
    adapter._postings = [dated_posting_with_date]
    asyncio.run(discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual))
    db_session.refresh(job)
    assert job.posted_at == original_date
    assert job.title == "Junior Full Stack Developer (updated)"

    # ... but a third fetch reporting a *different* date must not
    # overwrite the now-known original date.
    different_date = original_date - timedelta(days=5)
    adapter._postings = [
        RawJobPosting(
            external_id="ext-3",
            title="Junior Full Stack Developer (updated)",
            company="Acme",
            location="Islamabad",
            description="desc",
            url="https://example.test/jobs/3",
            posted_at=different_date,
            eligibility=RemoteEligibility.pakistan_eligible,
        )
    ]
    asyncio.run(discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual))
    db_session.refresh(job)
    assert job.posted_at == original_date


def test_run_discovery_records_source_failure_without_crashing(db_session, monkeypatch):
    adapter = _FakeAdapter(error=httpx.TimeoutException("simulated timeout"))
    _patch_single_source(monkeypatch, adapter)

    result = asyncio.run(
        discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual)
    )

    assert result["status"] == "succeeded"  # the run itself completes
    source_result = result["sources"][0]
    assert source_result["status"] == "failed"
    assert "simulated timeout" in source_result["error"]

    execution = db_session.query(SourceExecution).one()
    assert execution.status == RunStatus.failed
    assert execution.error_message is not None


def test_run_discovery_excludes_region_restricted_despite_matching_role(db_session, monkeypatch):
    # Role/level match, but the source's own structured data says this
    # posting is scoped to a country that isn't Pakistan - must be
    # excluded by eligibility, not saved as "unknown".
    restricted_posting = RawJobPosting(
        external_id="ext-4",
        title="Software Engineering Intern",
        company="Acme",
        location="Remote, United States",
        description="desc",
        url="https://example.test/jobs/4",
        posted_at=None,
        eligibility=RemoteEligibility.region_restricted,
    )
    adapter = _FakeAdapter(postings=[restricted_posting])
    _patch_single_source(monkeypatch, adapter)

    result = asyncio.run(
        discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual)
    )

    assert result["sources"][0]["matched"] == 0
    assert result["sources"][0]["created"] == 0
    assert result["sources"][0]["rejected_location"] == 1
    assert db_session.query(discovery_service.Job).count() == 0


def test_run_discovery_saves_an_old_posting_that_passes_role_level_and_location(db_session, monkeypatch):
    # Explicit, documented behavior change: posting age is no longer a
    # save-time rejection reason (see app.discovery.filters module
    # docstring) - an old-but-otherwise-matching posting is saved so it
    # can still appear in the "extended"/"all" freshness tiers.
    old_posting = RawJobPosting(
        external_id="ext-old",
        title="Software Engineering Intern",
        company="Acme",
        location="Remote",
        description="desc",
        url="https://example.test/jobs/old",
        posted_at=datetime.now(timezone.utc) - timedelta(days=400),
        eligibility=RemoteEligibility.worldwide,
    )
    adapter = _FakeAdapter(postings=[old_posting])
    _patch_single_source(monkeypatch, adapter)

    result = asyncio.run(
        discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual)
    )

    assert result["sources"][0]["matched"] == 1
    assert result["sources"][0]["created"] == 1
    job = db_session.query(discovery_service.Job).filter_by(external_id="ext-old").one()
    assert job.posted_at is not None


def test_run_discovery_persists_eligibility_and_priority_score(db_session, monkeypatch):
    islamabad_posting = RawJobPosting(
        external_id="ext-5",
        title="Software Engineering Intern",
        company="Acme",
        location="Islamabad, Pakistan",
        description="desc",
        url="https://example.test/jobs/5",
        posted_at=None,
        eligibility=RemoteEligibility.pakistan_eligible,
    )
    adapter = _FakeAdapter(postings=[islamabad_posting])
    _patch_single_source(monkeypatch, adapter)

    asyncio.run(discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual))

    job = db_session.query(discovery_service.Job).filter_by(external_id="ext-5").one()
    assert job.remote_eligibility == RemoteEligibility.pakistan_eligible
    assert job.priority_score == 0.30  # Islamabad/Rawalpindi weight


def test_run_discovery_skips_when_another_run_is_already_in_progress(db_session, monkeypatch):
    adapter = _FakeAdapter(postings=[MATCHING_POSTING])
    _patch_single_source(monkeypatch, adapter)

    # Simulate another in-flight discovery run (scheduled or manual).
    in_flight_run = DiscoveryRun(triggered_by=TriggeredBy.scheduler, status=RunStatus.running)
    db_session.add(in_flight_run)
    db_session.commit()

    result = asyncio.run(
        discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual)
    )

    assert result["status"] == "skipped_already_running"
    assert result["sources"] == []
    # Nothing was touched - the in-flight run is still the only one.
    assert db_session.query(DiscoveryRun).count() == 1


def test_run_discovery_skips_source_already_running(db_session, monkeypatch):
    adapter = _FakeAdapter(postings=[MATCHING_POSTING])
    _patch_single_source(monkeypatch, adapter)

    sources = discovery_service.ensure_configured_sources(db_session)
    source = sources[0]

    run = DiscoveryRun(triggered_by=TriggeredBy.manual, status=RunStatus.running)
    db_session.add(run)
    db_session.commit()
    db_session.refresh(run)

    # Simulate another in-flight execution for this exact source.
    in_flight = SourceExecution(discovery_run_id=run.id, source_id=source.id, status=RunStatus.running)
    db_session.add(in_flight)
    db_session.commit()

    weights = get_or_create_weights(db_session)
    result = asyncio.run(
        discovery_service._run_source(db_session, FakeAsyncClient({}), run, source, None, weights)
    )

    assert result["status"] == "skipped_already_running"
    assert result["created"] == 0


FAKE_TWO_SOURCE_CONFIG = [
    {"name": "Acme Greenhouse (Test)", "provider": "greenhouse", "identifier": "acme-gh-test"},
    {"name": "Acme Ashby (Test)", "provider": "ashby", "identifier": "acme-ashby-test"},
]


def _patch_two_sources(monkeypatch, adapters_by_provider: dict):
    monkeypatch.setattr(discovery_service, "CONFIGURED_SOURCES", FAKE_TWO_SOURCE_CONFIG)
    monkeypatch.setattr(
        discovery_service,
        "get_adapter",
        lambda provider, identifier, company_name: adapters_by_provider[provider],
    )


def test_run_discovery_counts_cross_source_duplicate(db_session, monkeypatch):
    # Same title+company as MATCHING_POSTING, but a different source
    # and a different external_id - this is the exact scenario
    # find_cross_source_duplicate flags (e.g. a company's Greenhouse
    # and Ashby boards both listing the same opening).
    duplicate_posting = RawJobPosting(
        external_id="ashby-ext-1",
        title=MATCHING_POSTING.title,
        company=MATCHING_POSTING.company,
        location="Remote",
        description="desc",
        url="https://example.test/ashby/jobs/1",
        posted_at=None,
        eligibility=RemoteEligibility.worldwide,
    )
    _patch_two_sources(
        monkeypatch,
        {
            "greenhouse": _FakeAdapter(postings=[MATCHING_POSTING]),
            "ashby": _FakeAdapter(postings=[duplicate_posting]),
        },
    )

    result = asyncio.run(discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual))

    by_name = {s["source"]: s for s in result["sources"]}
    assert by_name["Acme Greenhouse (Test)"]["created"] == 1
    assert by_name["Acme Greenhouse (Test)"]["duplicates"] == 0
    assert by_name["Acme Ashby (Test)"]["created"] == 1
    assert by_name["Acme Ashby (Test)"]["duplicates"] == 1

    executions = db_session.query(SourceExecution).all()
    duplicate_counts = {e.duplicate_count for e in executions}
    assert 1 in duplicate_counts

    jobs = db_session.query(discovery_service.Job).all()
    assert len(jobs) == 2
    assert all(job.possible_duplicate for job in jobs)


def test_run_discovery_tracks_pakistani_opportunities_in_matched_location(db_session, monkeypatch):
    pakistan_posting = RawJobPosting(
        external_id="pk-ext-1",
        title="Software Engineering Intern",
        company="Acme PK",
        location="Lahore, Pakistan",
        description="desc",
        url="https://example.test/jobs/pk-1",
        posted_at=None,
        eligibility=RemoteEligibility.pakistan_eligible,
    )
    _patch_single_source(monkeypatch, _FakeAdapter(postings=[pakistan_posting, NON_MATCHING_POSTING]))

    asyncio.run(discovery_service.run_discovery(db_session, FakeAsyncClient({}), TriggeredBy.manual))

    execution = db_session.query(SourceExecution).one()
    matched_location = execution.classification_breakdown["matched_location"]
    # Only the saved Pakistan posting counts here - the rejected
    # NON_MATCHING_POSTING must never inflate this, even though it has
    # its own (region_restricted) location category recorded in the
    # separate, all-postings "location" breakdown.
    assert sum(matched_location.values()) == 1
    assert "region_restricted_remote" not in matched_location or matched_location.get(
        "onsite_outside_pakistan", 0
    ) == 0
