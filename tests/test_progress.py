# SPDX-License-Identifier: AGPL-3.0-only
import json
import uuid
from types import SimpleNamespace

import pytest

from app.models import Job, Transcript
from app.noscribe_runner import progress_app
from app.progress import PREVIEW_LIMIT, ProgressWriter, job_progress
from app.queue import claim_job
from app.storage import job_dir
from conftest import sign_in
from test_auth import new_user


def writer_for(app, job):
    path = job_dir(app.extensions["settings"], job.id) / "attempts" / str(job.attempts) / "progress.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return ProgressWriter(path, job.lease_token)


@pytest.mark.parametrize("step,value,speakers,expected", [
    (1, 100, "none", 5), (2, 50, "auto", 27), (2, 100, "2", 50),
    (3, 50, "none", 52), (3, 50, "auto", 75), (3, 100, "none", 99),
    (3, 200, "auto", 99),
])
def test_phase_progress_matches_noscribe_and_never_claims_completion(tmp_path, step, value, speakers, expected):
    writer = ProgressWriter(tmp_path / "progress.json", uuid.uuid4())
    writer.set_progress(step, value, speakers)
    assert json.loads(writer.path.read_text())["percent"] == expected
    writer.set_progress(0, 0)  # noScribe clears its GUI after processing.
    assert writer.percent == expected
    writer.set_progress(3, 0, speakers)  # Model retries must not move the bar backwards.
    assert writer.percent >= expected


def test_live_preview_updates_survives_reload_and_never_publishes_download(app, client, upload):
    location = upload().json["url"]
    sessions = app.extensions["sessions"]
    job = claim_job(sessions)
    writer = writer_for(app, job)
    writer.append('S01: [00:00:00] Hallo <script>alert("x")</script>')
    writer.set_progress(3, 50)
    endpoint = location.replace("/jobs/", "/api/jobs/")
    first = client.get(endpoint)
    assert first.status_code == 200 and first.headers["Cache-Control"] == "no-store"
    assert first.json["job"]["progress"]["percent"] == 52
    assert first.json["job"]["progress"]["text"] == writer.text
    assert "lease_token" not in first.text
    page = client.get(location).text
    assert '&lt;script&gt;' in page and '<script>alert' not in page
    assert 'id="transcription-progress" max="100" value="52"' in page
    writer.append(" Noch ein Satz.")
    writer.write(force=True)
    assert client.get(endpoint).json["job"]["progress"]["text"].endswith("Noch ein Satz.")
    assert "Noch ein Satz." in client.get(location).text
    assert "text" not in client.get("/api/jobs").json["jobs"][0]["progress"]
    assert client.get(location + "/files/txt").status_code == 404
    with sessions() as db:
        assert db.get(Transcript, job.id) is None
    with sessions.begin() as db:
        db.get(Job, job.id).status = "completed"
    result = client.get(endpoint).json["job"]["progress"]
    assert result["percent"] == 100 and result["text"] == ""


@pytest.mark.parametrize("role", ["user", "admin"])
def test_live_preview_is_private_even_from_other_admin(app, client, upload, role):
    location = upload().json["url"]
    job = claim_job(app.extensions["sessions"])
    writer = writer_for(app, job)
    writer.append("Private live transcript")
    writer.set_progress(3, 25)
    endpoint = location.replace("/jobs/", "/api/jobs/")
    assert app.test_client().get(endpoint).status_code == 401
    other = sign_in(app.test_client(), new_user(app, role))
    for path in (location, endpoint):
        response = other.get(path)
        assert response.status_code == 404 and "Private live" not in response.text
    assert other.get("/api/jobs").json["jobs"] == []


def test_preview_is_discarded_after_lease_loss_failure_and_retry(app, client, upload, token):
    location = upload().json["url"]
    sessions, settings = app.extensions["sessions"], app.extensions["settings"]
    job = claim_job(sessions)
    writer = writer_for(app, job)
    writer.append("Old attempt")
    writer.set_progress(3, 60)
    job.lease_token = uuid.uuid4()
    assert job_progress(settings, job, include_text=True)["text"] == ""
    with sessions.begin() as db:
        db.get(Job, job.id).status = "failed"
    endpoint = location.replace("/jobs/", "/api/jobs/")
    assert client.get(endpoint).json["job"]["progress"]["text"] == ""
    assert client.post(location + "/retry", data={"csrf_token": token}).status_code == 303
    assert client.get(endpoint).json["job"]["progress"]["percent"] is None
    retried = claim_job(sessions)
    assert retried.attempts == 2
    writer.append(" Late write from old worker")
    writer.write(force=True)
    assert job_progress(settings, retried, include_text=True)["text"] == ""


@pytest.mark.parametrize("content", ['{"incomplete":', '[]', 'null', '{"version":1}', 'x' * 400_001],
                         ids=["incomplete", "array", "null", "missing-fields", "oversized"])
def test_invalid_or_missing_preview_does_not_break_status(app, upload, content):
    upload()
    job = claim_job(app.extensions["sessions"])
    writer = writer_for(app, job)
    assert job_progress(app.extensions["settings"], job)["percent"] is None
    writer.path.write_text(content)
    assert job_progress(app.extensions["settings"], job, include_text=True)["text"] == ""


def test_large_preview_is_bounded_without_changing_final_transcript(tmp_path):
    writer = ProgressWriter(tmp_path / "progress.json", uuid.uuid4())
    writer.append("ü" * PREVIEW_LIMIT + " last words")
    writer.write(force=True)
    data = json.loads(writer.path.read_text())
    assert len(data["text"]) == PREVIEW_LIMIT and data["text"].endswith("last words")
    assert data["truncated"] is True
    assert not writer.path.with_suffix(".tmp").exists()


def test_adapter_captures_only_segment_text_and_preserves_upstream_callbacks(tmp_path):
    writer = ProgressWriter(tmp_path / "progress.json", uuid.uuid4())
    logs, captured = [], []
    class Headless:
        def log(self, *args):
            logs.append(args[0])

        def _run_diarize_subprocess(self, audio, job):
            self.log("Operational speaker log")
            return ["speaker"]

        def _run_whisper_subprocess_stream(self, audio, job, on_segment):
            self.log("Secret operational path")
            on_segment({"text": "Hallo"})
            on_segment({"text": " Welt"})
            return "original result"

    app = progress_app(Headless, writer)()
    job = SimpleNamespace(speaker_detection="auto")
    assert app._run_diarize_subprocess("audio", job) == ["speaker"]
    assert json.loads(writer.path.read_text())["stage"] == "speakers"
    def on_segment(segment):
        captured.append(segment)
        app.log(segment["text"])
        app.log("Private file log", where="file")
        app.set_progress(3, len(captured) * 40, "auto")
    assert app._run_whisper_subprocess_stream("audio", job, on_segment) == "original result"
    assert len(captured) == 2 and "Secret operational path" in logs
    data = json.loads(writer.path.read_text())
    assert data["text"] == "Hallo Welt" and data["percent"] == 90
    assert data["stage"] == "finalizing"


def test_preview_write_failure_does_not_interrupt_transcription(tmp_path, monkeypatch):
    writer = ProgressWriter(tmp_path / "progress.json", uuid.uuid4())
    def unavailable(**kwargs):
        raise OSError("Disk unavailable")
    monkeypatch.setattr(writer, "write", unavailable)
    class Headless:
        def _run_whisper_subprocess_stream(self, audio, job, on_segment):
            on_segment({"text": "Hello"})
            return "success"
    app = progress_app(Headless, writer)()
    assert app._run_whisper_subprocess_stream("audio", SimpleNamespace(speaker_detection="none"), lambda s: None) == "success"
