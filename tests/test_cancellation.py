# SPDX-License-Identifier: AGPL-3.0-only
import sys
import threading
import uuid
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app.api_tokens import issue_token
from app.file_imports import claim_import, create_import, process_import
from app.models import EntraIdentity, Job, Transcript, User, WebhookDelivery, utcnow
from app.queue import claim_job, recover_stale_jobs
from app.services import JobService, ServiceError
from app.storage import job_dir
from app.worker import process_job
from conftest import TENANT


def service(app, user=None):
    return JobService(app.extensions["settings"], app.extensions["sessions"],
                      (user or app.config["TEST_USER"]).id)


def test_queued_cancel_is_idempotent_keeps_audio_and_can_be_retried(app, client, upload, token):
    location = upload().json["url"]
    assert client.post(location + "/cancel").status_code == 400
    assert client.post(location + "/cancel", data={"csrf_token": token}).status_code == 303
    assert client.post(location + "/cancel", data={"csrf_token": token}).status_code == 303
    assert client.get(location.replace("/jobs/", "/api/jobs/")).json["job"]["status"] == "cancelled"
    assert "Transkription abgebrochen" in client.get(location).text
    assert client.get(location + "/files/audio").status_code == 200
    assert client.get(location + "/files/txt").status_code == 404
    assert claim_job(app.extensions["sessions"]) is None
    assert client.post(location + "/retry", data={"csrf_token": token}).status_code == 303
    assert claim_job(app.extensions["sessions"]) is not None


def test_other_users_including_admins_cannot_cancel(app, client, upload):
    location = upload().json["url"]
    identity = location.rsplit("/", 1)[-1]
    with app.extensions["sessions"].begin() as db:
        other = User(entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())), display_name="Other", username="other@test", role="admin")
        db.add(other)
        db.flush()
    with pytest.raises(ServiceError) as error:
        service(app, other).cancel(identity)
    assert error.value.status == 404
    raw, _ = issue_token(app.extensions["settings"], app.extensions["sessions"], other, "Other test")
    assert app.test_client().post(f"/api/v1/jobs/{identity}/cancel", headers={"Authorization": "Bearer " + raw}).status_code == 404
    assert client.get(location.replace("/jobs/", "/api/jobs/")).json["job"]["status"] == "queued"


def test_running_cancellation_terminates_parent_and_child_before_acknowledging(app, upload, tmp_path, monkeypatch):
    upload()
    sessions = app.extensions["sessions"]
    job = claim_job(sessions)
    pids = tmp_path / "pids"
    child = "import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(60)"
    parent = ("import os,signal,subprocess,sys,time; from pathlib import Path; "
              "signal.signal(signal.SIGTERM,signal.SIG_IGN); "
              f"child=subprocess.Popen([sys.executable,'-c',{child!r}]); "
              f"Path({str(pids)!r}).write_text(str(os.getpid())+' '+str(child.pid)); time.sleep(60)")
    monkeypatch.setattr("app.worker.command_for", lambda *args: [sys.executable, "-c", parent])
    requested = []
    def tick():
        if pids.exists() and not requested:
            requested.append(service(app).cancel(job.id).status)
    process_job(replace(app.extensions["settings"], job_timeout=30), sessions, job, tick, threading.Event())
    assert requested == ["cancelling"]
    for identity in map(int, pids.read_text().split()):
        proc = Path(f"/proc/{identity}/stat")
        assert not proc.exists() or proc.read_text().split(")", 1)[1].split()[0] == "Z"
    with sessions() as db:
        current = db.get(Job, job.id)
        assert current.status == "cancelled" and current.finished_at and current.lease_token is None
        assert db.get(Transcript, job.id) is None
    assert (job_dir(app.extensions["settings"], job.id) / "original.wav").is_file()


def test_cancel_racing_with_success_does_not_publish_partial_output(app, upload, monkeypatch):
    upload()
    sessions = app.extensions["sessions"]
    job = claim_job(sessions)
    def finish_then_cancel(command, log_path, *args):
        Path(command[5]).write_text("<html>must not be published</html>")
        Path(log_path).write_text("Transcription completed successfully!")
        assert service(app).cancel(job.id).status == "cancelling"
        return 0
    monkeypatch.setattr("app.worker.run_process", finish_then_cancel)
    process_job(app.extensions["settings"], sessions, job, lambda: None, threading.Event())
    with sessions() as db:
        assert db.get(Job, job.id).status == "cancelled"
        assert db.get(Transcript, job.id) is None
    assert not (job_dir(app.extensions["settings"], job.id) / "transcript.txt").exists()


def test_completed_job_cannot_be_cancelled(app, upload):
    upload()
    with app.extensions["sessions"].begin() as db:
        job = db.scalar(select(Job))
        job.status = "completed"
    with pytest.raises(ServiceError) as error:
        service(app).cancel(job.id)
    assert error.value.status == 409


def test_import_cancellation_removes_partial_file_and_is_acknowledged(app, monkeypatch):
    settings, sessions = app.extensions["settings"], app.extensions["sessions"]
    job = create_import(settings, sessions, app.config["TEST_USER"].id,
        {"download_url": "https://files.oaiusercontent.com/demo.wav", "file_id": "test", "file_name": "demo.wav"},
        "de", "none", "cancel-test")
    claimed = claim_import(sessions)
    def download(settings, url, destination, heartbeat):
        destination.write_bytes(b"partial")
        assert service(app).cancel(job.id).status == "cancelling"
        heartbeat()
        raise AssertionError("Cancelled download continued")
    monkeypatch.setattr("app.file_imports.download_file", download)
    process_import(settings, sessions, claimed)
    with sessions() as db:
        current = db.get(Job, job.id)
        assert current.status == "cancelled" and current.remote_url_ciphertext is None
    assert not list(job_dir(settings, job.id).glob("*.part"))


def test_stale_cancellation_does_not_falsely_claim_processes_stopped(app, upload):
    upload()
    sessions = app.extensions["sessions"]
    job = claim_job(sessions)
    service(app).cancel(job.id)
    with sessions.begin() as db:
        db.get(Job, job.id).heartbeat_at = utcnow() - timedelta(minutes=10)
    assert recover_stale_jobs(sessions, 180) == 1
    with sessions() as db:
        current = db.get(Job, job.id)
        assert current.status == "failed" and "Abbruch konnte nicht bestätigt" in current.error


def test_cancel_api_and_webhook(app, upload):
    import json
    from app.webhooks import prepare_webhook
    upload()
    settings, sessions = app.extensions["settings"], app.extensions["sessions"]
    fields, _ = prepare_webhook("https://example.test/hook", "", settings)
    with sessions.begin() as db:
        job = db.scalar(select(Job))
        for key, value in fields.items():
            setattr(job, key, value)
    raw, _ = issue_token(settings, sessions, app.config["TEST_USER"], "Cancellation test")
    response = app.test_client().post(f"/api/v1/jobs/{job.id}/cancel", headers={"Authorization": "Bearer " + raw})
    assert response.status_code == 200 and response.json["job"]["status"] == "cancelled"
    with sessions() as db:
        payload = json.loads(db.scalar(select(WebhookDelivery)).payload)
        assert payload["type"] == "transcription.cancelled" and payload["job"]["transcript_url"] is None


def test_cancel_mcp_is_owner_bound_and_returns_status(app, upload):
    from test_mcp import credential, http_server, rpc
    upload()
    with app.extensions["sessions"]() as db:
        job = db.scalar(select(Job))
    raw, _ = credential(app)
    with http_server(app) as settings:
        result = rpc(settings, raw, "tools/call", {"name": "cancel_transcription", "arguments": {"job_id": str(job.id)}})
        assert result.json()["result"]["structuredContent"]["job"]["status"] == "cancelled"
