from app.models import Job, JobSource, SourceType


def _seed_job(db_session, title="Python Developer", company="Acme", external_id="job-1"):
    source = (
        db_session.query(JobSource)
        .filter(JobSource.provider == "greenhouse", JobSource.identifier == "seed-co")
        .one_or_none()
    )
    if source is None:
        source = JobSource(name="Seed Co", source_type=SourceType.api, provider="greenhouse", identifier="seed-co")
        db_session.add(source)
        db_session.commit()
        db_session.refresh(source)

    job = Job(source_id=source.id, external_id=external_id, title=title, company=company, url="https://x/job")
    db_session.add(job)
    db_session.commit()
    db_session.refresh(job)
    return job


# --- create / duplicate prevention -----------------------------------


def test_create_application_from_job(client, db_session):
    job = _seed_job(db_session)
    res = client.post("/applications", json={"job_id": job.id})
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "interested"
    assert body["job"]["id"] == job.id
    assert body["job_url"] == "https://x/job"
    assert len(body["status_history"]) == 1
    assert body["status_history"][0]["from_status"] is None
    assert body["status_history"][0]["to_status"] == "interested"


def test_create_application_rejects_invalid_job_id(client):
    res = client.post("/applications", json={"job_id": 999999})
    assert res.status_code == 404


def test_create_application_rejects_duplicate(client, db_session):
    job = _seed_job(db_session)
    first = client.post("/applications", json={"job_id": job.id})
    assert first.status_code == 201
    second = client.post("/applications", json={"job_id": job.id})
    assert second.status_code == 409


def test_create_application_with_explicit_status(client, db_session):
    job = _seed_job(db_session)
    res = client.post("/applications", json={"job_id": job.id, "status": "to_apply"})
    assert res.status_code == 201
    assert res.json()["status"] == "to_apply"


# --- retrieve / list ----------------------------------------------------


def test_get_application_not_found(client):
    res = client.get("/applications/999999")
    assert res.status_code == 404


def test_get_application_found(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()
    res = client.get(f"/applications/{created['id']}")
    assert res.status_code == 200
    assert res.json()["job"]["title"] == "Python Developer"


def test_list_applications_empty(client):
    res = client.get("/applications")
    assert res.status_code == 200
    body = res.json()
    assert body["items"] == []
    assert body["total"] == 0


def test_list_applications_filter_by_status(client, db_session):
    job_a = _seed_job(db_session, title="Job A", external_id="a")
    job_b = _seed_job(db_session, title="Job B", external_id="b")
    client.post("/applications", json={"job_id": job_a.id, "status": "interested"})
    client.post("/applications", json={"job_id": job_b.id, "status": "applied"})

    res = client.get("/applications", params={"status": "applied"})
    body = res.json()
    assert body["total"] == 1
    assert body["items"][0]["job"]["title"] == "Job B"


def test_list_applications_search_by_title_and_company(client, db_session):
    job_a = _seed_job(db_session, title="Backend Engineer", company="Acme", external_id="a")
    job_b = _seed_job(db_session, title="Data Scientist", company="Globex", external_id="b")
    client.post("/applications", json={"job_id": job_a.id})
    client.post("/applications", json={"job_id": job_b.id})

    by_title = client.get("/applications", params={"search": "backend"}).json()
    assert by_title["total"] == 1
    assert by_title["items"][0]["job"]["company"] == "Acme"

    by_company = client.get("/applications", params={"search": "globex"}).json()
    assert by_company["total"] == 1
    assert by_company["items"][0]["job"]["title"] == "Data Scientist"


# --- update / status transitions / history -------------------------------


def test_update_application_status_records_history(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()

    res = client.patch(f"/applications/{created['id']}", json={"status": "applied"})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "applied"
    assert body["applied_at"] is not None  # auto-filled on real transition, never invented beforehand
    assert len(body["status_history"]) == 2
    assert body["status_history"][-1]["from_status"] == "interested"
    assert body["status_history"][-1]["to_status"] == "applied"


def test_update_application_status_note_attached_to_history_entry(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()

    res = client.patch(
        f"/applications/{created['id']}", json={"status": "rejected", "status_note": "No response after 3 weeks"}
    )
    body = res.json()
    assert body["status_history"][-1]["note"] == "No response after 3 weeks"


def test_update_application_does_not_duplicate_history_for_unchanged_status(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()

    client.patch(f"/applications/{created['id']}", json={"status": "interested"})
    res = client.get(f"/applications/{created['id']}")
    assert len(res.json()["status_history"]) == 1


def test_update_application_dates_and_job_url(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()

    res = client.patch(
        f"/applications/{created['id']}",
        json={"deadline": "2027-01-15T00:00:00Z", "interview_at": "2027-01-20T10:00:00Z"},
    )
    body = res.json()
    assert body["deadline"].startswith("2027-01-15")
    assert body["interview_at"].startswith("2027-01-20")


def test_update_application_not_found(client):
    res = client.patch("/applications/999999", json={"status": "applied"})
    assert res.status_code == 404


# --- delete ----------------------------------------------------------------


def test_delete_application(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()

    res = client.delete(f"/applications/{created['id']}")
    assert res.status_code == 204
    assert client.get(f"/applications/{created['id']}").status_code == 404


def test_delete_application_allows_recreating_for_same_job(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()
    client.delete(f"/applications/{created['id']}")

    res = client.post("/applications", json={"job_id": job.id})
    assert res.status_code == 201


# --- notes ----------------------------------------------------------------


def test_add_and_list_notes(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()

    res = client.post(f"/applications/{created['id']}/notes", json={"content": "Referred by a friend"})
    assert res.status_code == 201
    note = res.json()
    assert note["content"] == "Referred by a friend"

    fetched = client.get(f"/applications/{created['id']}").json()
    assert len(fetched["notes"]) == 1


def test_edit_note(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()
    note = client.post(f"/applications/{created['id']}/notes", json={"content": "Draft note"}).json()

    res = client.patch(f"/applications/{created['id']}/notes/{note['id']}", json={"content": "Final note"})
    assert res.status_code == 200
    assert res.json()["content"] == "Final note"


def test_edit_note_not_found(client, db_session):
    job = _seed_job(db_session)
    created = client.post("/applications", json={"job_id": job.id}).json()
    res = client.patch(f"/applications/{created['id']}/notes/999999", json={"content": "x"})
    assert res.status_code == 404


# --- dashboard statistics ----------------------------------------------


def test_dashboard_statistics_reflect_real_records(client, db_session):
    jobs = [_seed_job(db_session, title=f"Job {i}", external_id=str(i)) for i in range(5)]
    client.post("/applications", json={"job_id": jobs[0].id, "status": "interested"})
    client.post("/applications", json={"job_id": jobs[1].id, "status": "applied"})
    client.post("/applications", json={"job_id": jobs[2].id, "status": "interview"})
    client.post("/applications", json={"job_id": jobs[3].id, "status": "offer"})
    client.post("/applications", json={"job_id": jobs[4].id, "status": "rejected"})

    res = client.get("/applications/dashboard")
    assert res.status_code == 200
    body = res.json()
    assert body["total_saved"] == 5
    assert body["total_applied"] == 4  # applied, interview, offer, rejected - not "interested"
    assert body["active_interviews"] == 1
    assert body["offers"] == 1
    assert body["rejections"] == 1


def test_dashboard_statistics_empty(client):
    res = client.get("/applications/dashboard")
    body = res.json()
    assert body == {
        "total_saved": 0,
        "total_applied": 0,
        "active_interviews": 0,
        "active_assessments": 0,
        "offers": 0,
        "rejections": 0,
    }


# --- job list reflects application status ---------------------------------


def test_job_list_reflects_application_status(client, db_session):
    job = _seed_job(db_session)
    assert client.get(f"/jobs/{job.id}").json()["application_status"] is None

    client.post("/applications", json={"job_id": job.id, "status": "to_apply"})
    assert client.get(f"/jobs/{job.id}").json()["application_status"] == "to_apply"


# --- CSV export (Phase 8) --------------------------------------------------


def test_export_csv_empty(client):
    res = client.get("/applications/export.csv")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    assert "attachment" in res.headers["content-disposition"]
    lines = res.text.strip().splitlines()
    assert lines == ["title,company,location,source,url,status,applied_at,last_updated,notes"]


def test_export_csv_includes_real_application_data(client, db_session):
    job = _seed_job(db_session, title="Backend Intern", company="Acme")
    app_id = client.post("/applications", json={"job_id": job.id, "status": "applied"}).json()["id"]
    client.post(f"/applications/{app_id}/notes", json={"content": "Referred by a friend"})

    res = client.get("/applications/export.csv")
    lines = res.text.strip().splitlines()
    assert len(lines) == 2
    row = lines[1]
    assert "Backend Intern" in row
    assert "Acme" in row
    assert "applied" in row
    assert "Referred by a friend" in row
