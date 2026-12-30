def test_get_profile_creates_blank_singleton(client):
    res = client.get("/profile")
    assert res.status_code == 200
    body = res.json()
    # Never fabricated: a first-time read is blank, not placeholder content.
    assert body["education"] == []
    assert body["skills"] == []
    assert body["experience"] == []
    assert body["projects"] == []
    assert body["preferred_roles"] == []
    assert body["preferred_locations"] == []
    assert body["seniority"] is None
    assert body["experience_level"] is None
    assert body["remote_preference"] == "no_preference"


def test_get_profile_is_idempotent_singleton(client):
    first = client.get("/profile").json()
    second = client.get("/profile").json()
    assert first["id"] == second["id"]


def test_put_profile_updates_fields(client):
    payload = {
        "skills": ["python", "react"],
        "preferred_roles": ["software engineer"],
        "preferred_locations": ["Islamabad"],
        "seniority": "fresh_graduate",
        "experience_level": "0-1",
        "remote_preference": "remote_only",
        "education": [
            {"degree": "BS Computer Science", "institution": "FAST-NUCES", "start_year": 2021, "end_year": 2025}
        ],
        "experience": [],
        "projects": [{"name": "JobPilot AI", "technologies": ["FastAPI", "Next.js"]}],
        "salary_expectation_min": 80000,
        "salary_expectation_max": 150000,
        "salary_currency": "PKR",
    }
    res = client.put("/profile", json=payload)
    assert res.status_code == 200
    body = res.json()
    assert body["skills"] == ["python", "react"]
    assert body["seniority"] == "fresh_graduate"
    assert body["experience_level"] == "0-1"
    assert body["remote_preference"] == "remote_only"
    assert body["education"][0]["institution"] == "FAST-NUCES"
    assert body["salary_currency"] == "PKR"

    # Persisted, not just echoed back.
    refetched = client.get("/profile").json()
    assert refetched["skills"] == ["python", "react"]
    assert refetched["experience_level"] == "0-1"


def test_put_profile_omitted_fields_reset_to_blank(client):
    client.put("/profile", json={"skills": ["python"], "experience_level": "3+"})
    res = client.put("/profile", json={})
    body = res.json()
    # A full replace, not a partial merge - omitted fields go back to
    # their blank default rather than retaining stale values.
    assert body["skills"] == []
    assert body["experience_level"] is None


def test_put_profile_accepts_any_experience_level(client):
    res = client.put("/profile", json={"experience_level": "any"})
    assert res.status_code == 200
    assert res.json()["experience_level"] == "any"


def test_put_profile_recomputes_existing_job_matches(client, db_session):
    from app.models import Job, JobSource, SourceType

    source = JobSource(name="Seed Co", source_type=SourceType.api, provider="greenhouse", identifier="seed-co")
    db_session.add(source)
    db_session.commit()
    db_session.refresh(source)

    job = Job(source_id=source.id, external_id="job-1", title="Junior Python Developer")
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)

    assert job.match is None

    client.put("/profile", json={"skills": ["python"]})

    res = client.get(f"/jobs/{job.id}")
    body = res.json()
    assert body["match"] is not None
    assert "python" in body["match"]["matching_skills"]
