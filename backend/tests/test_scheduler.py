import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app import scheduler as scheduler_module
from app.models import DiscoveryRun, RunStatus, TriggeredBy
from tests.conftest import TestingSessionLocal, test_engine


def test_should_run_initial_discovery_with_no_prior_run(db_session):
    assert scheduler_module.should_run_initial_discovery(db_session) is True


def test_should_run_initial_discovery_skips_recent_run(db_session):
    recent = DiscoveryRun(
        triggered_by=TriggeredBy.manual,
        status=RunStatus.succeeded,
        started_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        finished_at=datetime.now(timezone.utc) - timedelta(minutes=4),
    )
    db_session.add(recent)
    db_session.commit()

    assert scheduler_module.should_run_initial_discovery(db_session) is False


def test_should_run_initial_discovery_runs_when_last_run_is_stale(db_session, monkeypatch):
    monkeypatch.setattr(scheduler_module.settings, "discovery_interval_hours", 6)
    stale = DiscoveryRun(
        triggered_by=TriggeredBy.scheduler,
        status=RunStatus.succeeded,
        started_at=datetime.now(timezone.utc) - timedelta(hours=7),
        finished_at=datetime.now(timezone.utc) - timedelta(hours=7),
    )
    db_session.add(stale)
    db_session.commit()

    assert scheduler_module.should_run_initial_discovery(db_session) is True


def test_should_run_initial_discovery_skips_while_another_run_is_in_progress(db_session):
    running = DiscoveryRun(triggered_by=TriggeredBy.manual, status=RunStatus.running)
    db_session.add(running)
    db_session.commit()

    assert scheduler_module.should_run_initial_discovery(db_session) is False


def test_scheduler_lock_prevents_a_second_owner(monkeypatch):
    # Real Postgres advisory lock against the test database - proves
    # duplicate startup protection (requirement #5/#14), not just a
    # mocked assertion.
    monkeypatch.setattr(scheduler_module, "engine", test_engine)

    first = scheduler_module.acquire_scheduler_lock()
    assert first is not None
    try:
        second = scheduler_module.acquire_scheduler_lock()
        assert second is None  # another "process" already owns it
    finally:
        scheduler_module.release_scheduler_lock(first)

    # Lock released - a new attempt now succeeds.
    third = scheduler_module.acquire_scheduler_lock()
    assert third is not None
    scheduler_module.release_scheduler_lock(third)


def test_run_discovery_job_never_raises_on_unexpected_error(monkeypatch):
    async def _boom(db, client, triggered_by):
        raise RuntimeError("simulated crash")

    monkeypatch.setattr(scheduler_module, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(scheduler_module, "run_discovery", _boom)

    # Must not raise - an uncaught exception here would be able to stop
    # APScheduler from firing this job's next occurrence.
    asyncio.run(scheduler_module._run_discovery_job(TriggeredBy.scheduler))


def test_run_discovery_job_calls_run_discovery_with_given_trigger(monkeypatch):
    calls = []

    async def _fake_run_discovery(db, client, triggered_by):
        calls.append(triggered_by)
        return {"status": "succeeded"}

    monkeypatch.setattr(scheduler_module, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(scheduler_module, "run_discovery", _fake_run_discovery)

    asyncio.run(scheduler_module._run_discovery_job(TriggeredBy.scheduler))

    assert calls == [TriggeredBy.scheduler]


def test_run_initial_discovery_if_due_skips_when_not_due(db_session, monkeypatch):
    recent = DiscoveryRun(triggered_by=TriggeredBy.manual, status=RunStatus.succeeded)
    db_session.add(recent)
    db_session.commit()

    called = []

    async def _fake_run_discovery_job(triggered_by):
        called.append(triggered_by)

    monkeypatch.setattr(scheduler_module, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(scheduler_module, "_run_discovery_job", _fake_run_discovery_job)

    asyncio.run(scheduler_module._run_initial_discovery_if_due())

    assert called == []


def test_run_initial_discovery_if_due_runs_when_due(db_session, monkeypatch):
    # db_session isn't used directly, but requesting it resets the test
    # schema so no DiscoveryRun left over from another test leaks in
    # (_run_initial_discovery_if_due opens its own session via the
    # monkeypatched SessionLocal, bound to the same test database).
    called = []

    async def _fake_run_discovery_job(triggered_by):
        called.append(triggered_by)

    monkeypatch.setattr(scheduler_module, "SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(scheduler_module, "_run_discovery_job", _fake_run_discovery_job)

    asyncio.run(scheduler_module._run_initial_discovery_if_due())

    assert called == [TriggeredBy.scheduler]


def test_start_scheduler_registers_recurring_job_and_shuts_down_cleanly(monkeypatch):
    # AsyncIOScheduler.start() needs a running event loop to attach to.
    monkeypatch.setattr(scheduler_module.settings, "run_discovery_on_startup", False)

    async def _check():
        scheduler = scheduler_module.start_scheduler()
        try:
            job = scheduler.get_job(scheduler_module.RECURRING_JOB_ID)
            assert job is not None
            assert job.next_run_time is not None
            # No initial-run job was scheduled, since run_discovery_on_startup
            # was disabled for this test.
            assert scheduler.get_job(scheduler_module.INITIAL_JOB_ID) is None
        finally:
            scheduler_module.shutdown_scheduler(scheduler)
            # AsyncIOScheduler defers shutdown onto the next loop
            # iteration (call_soon_threadsafe) - yield so it actually runs
            # before asserting on the resulting state.
            await asyncio.sleep(0)
        assert scheduler.running is False

    asyncio.run(_check())


def test_start_scheduler_schedules_initial_job_when_enabled(monkeypatch):
    monkeypatch.setattr(scheduler_module.settings, "run_discovery_on_startup", True)

    async def _check():
        scheduler = scheduler_module.start_scheduler()
        try:
            assert scheduler.get_job(scheduler_module.INITIAL_JOB_ID) is not None
        finally:
            scheduler_module.shutdown_scheduler(scheduler)

    asyncio.run(_check())
