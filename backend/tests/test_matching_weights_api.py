def test_get_weights_returns_defaults(client):
    res = client.get("/matching/weights")
    assert res.status_code == 200
    body = res.json()
    assert body["skill_weight"] == 0.40
    assert body["role_seniority_weight"] == 0.25
    assert body["location_weight"] == 0.25
    assert body["suitability_weight"] == 0.10


def test_put_weights_updates_values(client):
    res = client.put(
        "/matching/weights",
        json={"skill_weight": 0.5, "role_seniority_weight": 0.2, "location_weight": 0.2, "suitability_weight": 0.1},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["skill_weight"] == 0.5

    refetched = client.get("/matching/weights").json()
    assert refetched["skill_weight"] == 0.5


def test_put_weights_rejects_sum_not_equal_one(client):
    res = client.put(
        "/matching/weights",
        json={"skill_weight": 0.5, "role_seniority_weight": 0.5, "location_weight": 0.5, "suitability_weight": 0.5},
    )
    assert res.status_code == 422


def test_put_weights_recomputes_existing_matches(client, db_session):
    from app.models import CandidateProfile, Job, JobSource, SourceType

    source = JobSource(name="Seed Co", source_type=SourceType.api, provider="greenhouse", identifier="seed-co")
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    job = Job(source_id=source.id, external_id="job-1", title="Python Developer", description="Needs Python.")
    db_session.add(job)
    profile = CandidateProfile(skills=["python"])
    db_session.add(profile)
    db_session.commit()
    db_session.refresh(job)

    client.put("/profile", json={"skills": ["python"]})
    before = client.get(f"/jobs/{job.id}").json()["match"]["overall_score"]

    client.put(
        "/matching/weights",
        json={"skill_weight": 1.0, "role_seniority_weight": 0.0, "location_weight": 0.0, "suitability_weight": 0.0},
    )
    after = client.get(f"/jobs/{job.id}").json()["match"]["overall_score"]

    assert after != before
    assert after == 100.0
