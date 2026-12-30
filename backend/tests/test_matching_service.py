from app.matching.service import compute_and_save_match, get_or_create_weights, recompute_all_matches
from app.models import CandidateProfile, Job, JobSource, SourceType


def _source(db_session) -> JobSource:
    source = JobSource(name="Seed Co", source_type=SourceType.api, provider="greenhouse", identifier="seed-co")
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)
    return source


def test_get_or_create_weights_creates_default_singleton(db_session):
    weights = get_or_create_weights(db_session)
    assert weights.skill_weight == 0.40
    assert weights.role_seniority_weight == 0.25
    assert weights.location_weight == 0.25
    assert weights.suitability_weight == 0.10

    again = get_or_create_weights(db_session)
    assert again.id == weights.id


def test_compute_and_save_match_creates_row(db_session):
    source = _source(db_session)
    job = Job(source_id=source.id, external_id="job-1", title="Junior Python Developer", description="Needs Python.")
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)

    profile = CandidateProfile(skills=["python"])
    db_session.add(profile)
    db_session.commit()
    db_session.refresh(profile)

    weights = get_or_create_weights(db_session)
    match = compute_and_save_match(db_session, profile, job, weights)
    db_session.commit()

    assert match.job_id == job.id
    assert "python" in match.matching_skills
    db_session.refresh(job)
    assert job.raw_score == match.overall_score


def test_compute_and_save_match_updates_existing_row_not_duplicate(db_session):
    source = _source(db_session)
    job = Job(source_id=source.id, external_id="job-1", title="Python Developer", description="Needs Python.")
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)

    profile = CandidateProfile(skills=[])
    db_session.add(profile)
    db_session.commit()
    db_session.refresh(profile)
    weights = get_or_create_weights(db_session)

    compute_and_save_match(db_session, profile, job, weights)
    db_session.commit()

    profile.skills = ["python"]
    db_session.commit()
    compute_and_save_match(db_session, profile, job, weights)
    db_session.commit()
    db_session.refresh(job)

    assert job.match is not None
    assert job.match.matching_skills == ["python"]


def test_recompute_all_matches_updates_every_job(db_session):
    source = _source(db_session)
    job_a = Job(source_id=source.id, external_id="a", title="Python Developer", description="Needs Python.")
    job_b = Job(source_id=source.id, external_id="b", title="Go Developer", description="Needs Go.")
    db_session.add_all([job_a, job_b])
    db_session.commit()

    profile = CandidateProfile(skills=["python"])
    db_session.add(profile)
    db_session.commit()

    count = recompute_all_matches(db_session)
    assert count == 2

    db_session.refresh(job_a)
    db_session.refresh(job_b)
    assert job_a.match.skill_score == 1.0
    assert job_b.match.skill_score == 0.0


def test_recompute_all_matches_without_profile_is_a_noop(db_session):
    source = _source(db_session)
    job = Job(source_id=source.id, external_id="a", title="Python Developer")
    db_session.add(job)
    db_session.commit()

    count = recompute_all_matches(db_session)
    assert count == 0
    db_session.refresh(job)
    assert job.match is None
