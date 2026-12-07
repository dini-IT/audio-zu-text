# SPDX-License-Identifier: AGPL-3.0-only
import io
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.models import Job, Transcript, Worker, utcnow
from app.storage import job_dir


def test_upload_keeps_original_and_queues_job(app, client, upload, audio_bytes):
    response = upload()
    assert response.status_code == 201
    assert client.get(response.json["url"]).status_code == 200
    jobs = client.get("/api/jobs").json["jobs"]
    assert len(jobs) == 1
    job = jobs[0]
    assert job["status"] == "queued"
    assert job["duration_seconds"] == 1.0
    assert client.get(f"/jobs/{job['id']}/files/audio").data == audio_bytes
    assert client.get(f"/jobs/{job['id']}/files/html").status_code == 404


def test_duplicate_names_never_overwrite(app, client, upload):
    assert upload("../../notiz.wav").status_code == 201
    assert upload("../../notiz.wav").status_code == 201
    jobs = client.get("/api/jobs").json["jobs"]
    assert len(jobs) == 2 and jobs[0]["id"] != jobs[1]["id"]
    assert all(job["filename"] == "notiz.wav" for job in jobs)
    root = app.extensions["settings"].data_dir
    assert len(list(root.glob("recordings/*/original.wav"))) == 2


def test_rejects_fake_audio_and_cleans_directory(app, client, token):
    response = client.post("/jobs", data={"audio": (io.BytesIO(b"not audio"), "fake.mp3"),
                           "csrf_token": token}, headers={"Accept": "application/json"})
    assert response.status_code == 400
    assert client.get("/api/jobs").json["total"] == 0
    assert list((app.extensions["settings"].data_dir / "recordings").iterdir()) == []


def test_csrf_and_host_protection(client, audio_bytes):
    response = client.post("/jobs", data={"audio": (io.BytesIO(audio_bytes), "test.wav")})
    assert response.status_code == 400
    assert client.get("/", headers={"Host": "attacker.invalid"}).status_code == 400


def test_upload_size_limit(client, token):
    response = client.post("/jobs", data={"audio": (io.BytesIO(b"x" * 1024 * 1024), "big.wav"),
                           "csrf_token": token}, headers={"Accept": "application/json"})
    assert response.status_code == 413
    assert "gross" in response.json["error"]


def test_invalid_options_and_format(upload):
    assert upload(language="de; touch /tmp/oops").status_code == 400
    assert upload(speakers="999").status_code == 400
    assert upload("note.html").status_code == 400


def test_retry_requires_failed_and_preserves_audio(app, client, upload, token):
    location = upload().json["url"]
    assert client.post(location + "/retry", data={"csrf_token": token}).status_code == 409
    with app.extensions["sessions"].begin() as session:
        job = session.scalar(select(Job))
        job.status = "failed"
        job.error = "interrupted"
        job.finished_at = utcnow()
    assert client.post(location + "/retry", data={"csrf_token": token}).status_code == 303
    assert client.get("/api/jobs").json["jobs"][0]["status"] == "queued"
    assert client.get(location + "/files/audio").status_code == 200


def test_worker_readiness_expires(app, client):
    with app.extensions["sessions"].begin() as session:
        session.add(Worker(id="worker", state="ready", heartbeat_at=utcnow()))
    assert client.get("/api/jobs").json["worker"]["state"] == "ready"
    with app.extensions["sessions"].begin() as session:
        session.get(Worker, "worker").heartbeat_at = utcnow() - timedelta(minutes=5)
    assert client.get("/api/jobs").json["worker"]["state"] == "offline"


def test_transcript_is_escaped_and_html_is_attachment(app, client, upload):
    location = upload().json["url"]
    with app.extensions["sessions"].begin() as session:
        job = session.scalar(select(Job))
        job.status = "completed"
        session.add(Transcript(job_id=job.id, text_content='<script>alert("x")</script>',
                               html_content='<html><body>Text</body></html>'))
    assert "&lt;script&gt;" in client.get(location).get_data(as_text=True)
    response = client.get(location + "/files/html")
    assert response.headers["Content-Disposition"].startswith("attachment;")
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert client.get(f"/jobs/{uuid.uuid4()}/files/audio").status_code == 404


def test_search_is_literal_and_health_checks_database(client, upload):
    upload("100% Gedanken.wav")
    upload("andere.wav")
    assert client.get("/api/jobs?q=%25").json["total"] == 1
    assert client.get("/healthz").json == {"status": "ok"}


def test_recordings_pages_use_selected_size_and_stable_newest_first_order(app, client):
    owner_id = app.config["TEST_USER"].id
    start = utcnow()
    fields = dict(extension=".wav", size_bytes=1, duration_seconds=1, language="de",
                  speakers="none", model="small", status="completed")
    with app.extensions["sessions"].begin() as db:
        for number in range(1, 106):
            db.add(Job(id=uuid.UUID(int=number), owner_id=owner_id, filename=f"Aufnahme-{number:03}.wav",
                       created_at=start + timedelta(seconds=number // 2), **fields))
        db.add(Job(legacy_unassigned=True, filename="Aufnahme-privat.wav", **fields))

    expected = [f"Aufnahme-{number:03}.wav" for number in range(105, 0, -1)]
    for query, size in [({}, 10), ({"page_size": 25}, 25), ({"page_size": 50}, 50),
                        ({"page_size": 100}, 100), ({"page_size": 101}, 10)]:
        first = client.get("/api/jobs", query_string=query).json
        assert first["total"] == len(expected) and first["page"] == 1
        assert first["pages"] == (len(expected) + size - 1) // size
        assert [row["filename"] for row in first["jobs"]] == expected[:size]
        second = client.get("/api/jobs", query_string={**query, "page": 2}).json
        assert [row["filename"] for row in second["jobs"]] == expected[size:2 * size]

    filtered = client.get("/api/jobs?q=Aufnahme-10&page_size=25&page=99").json
    assert (filtered["total"], filtered["page"], filtered["pages"]) == (6, 1, 1)
    assert [row["filename"] for row in filtered["jobs"]] == expected[:6]
    empty = client.get("/api/jobs?q=kein-treffer&page=2").json
    assert (empty["jobs"], empty["page"], empty["pages"]) == ([], 1, 1)
