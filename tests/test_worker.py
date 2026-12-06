# SPDX-License-Identifier: AGPL-3.0-only
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import Job, Transcript, utcnow
from app.noscribe import TranscriptionError, run_process
from app.queue import claim_job, recover_stale_jobs
from app.storage import job_dir
from app.worker import process_job


def test_workers_cannot_claim_same_job(app, upload):
    upload()
    sessions = app.extensions["sessions"]
    barrier = threading.Barrier(2)
    def claim():
        barrier.wait()
        return claim_job(sessions)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: claim(), range(2)))
    assert len([job for job in results if job is not None]) == 1
    assert next(job for job in results if job is not None).attempts == 1


def test_claim_skips_locked_row(app, upload):
    upload("first.wav")
    upload("second.wav")
    sessions = app.extensions["sessions"]
    with sessions.begin() as session:
        locked = session.scalar(select(Job).order_by(Job.created_at).with_for_update().limit(1))
        claimed = claim_job(sessions)
        assert claimed.id != locked.id


def test_stale_job_can_be_retried(app, upload):
    upload()
    sessions = app.extensions["sessions"]
    job = claim_job(sessions)
    with sessions.begin() as session:
        session.get(Job, job.id).heartbeat_at = utcnow() - timedelta(minutes=10)
    assert recover_stale_jobs(sessions, 180) == 1
    with sessions() as session:
        current = session.get(Job, job.id)
        assert current.status == "failed" and current.lease_token is None
    assert (job_dir(app.extensions["settings"], job.id) / "original.wav").is_file()


def test_successful_worker_publishes_html_and_text(app, upload, monkeypatch):
    upload()
    sessions = app.extensions["sessions"]
    job = claim_job(sessions)
    def fake_cli(command, log_path, tick, stop_event, timeout):
        assert command[3] == "app.noscribe_runner" and "--no-gui" in command
        tick()
        Path(command[5]).write_text('<html><head><style>hidden css</style></head><body><p>Hallo &amp; willkommen.</p><p>Zweite Zeile.</p></body></html>')
        Path(log_path).write_text("Transcription completed successfully!")
        return 0
    monkeypatch.setattr("app.worker.run_process", fake_cli)
    process_job(app.extensions["settings"], sessions, job, lambda: None, threading.Event())
    with sessions() as session:
        assert session.get(Job, job.id).status == "completed"
        assert session.get(Transcript, job.id).text_content == "Hallo & willkommen.\n\nZweite Zeile.\n"
    assert (job_dir(app.extensions["settings"], job.id) / "transcript.txt").read_text() == "Hallo & willkommen.\n\nZweite Zeile.\n"


def test_failed_cli_does_not_publish_partial_output(app, upload, monkeypatch):
    upload()
    sessions = app.extensions["sessions"]
    job = claim_job(sessions)
    def fail(command, log_path, *args):
        Path(command[5]).write_text("<html><body>partial</body></html>")
        Path(log_path).write_text("error")
        return 1
    monkeypatch.setattr("app.worker.run_process", fail)
    process_job(app.extensions["settings"], sessions, job, lambda: None, threading.Event())
    with sessions() as session:
        assert session.get(Job, job.id).status == "failed"
        assert session.get(Transcript, job.id) is None
    assert not (job_dir(app.extensions["settings"], job.id) / "transcript.html").exists()

    with sessions() as session:
        assert session.get(Transcript, job.id) is None


def test_old_worker_cannot_publish_after_lease_is_lost(app, upload, monkeypatch):
    upload()
    sessions = app.extensions["sessions"]
    job = claim_job(sessions)
    def fake_cli(command, log_path, *args):
        Path(command[5]).write_text("<html><body>old worker</body></html>")
        Path(log_path).write_text("Transcription completed successfully!")
        with sessions.begin() as session:
            session.get(Job, job.id).lease_token = uuid.uuid4()
        return 0
    monkeypatch.setattr("app.worker.run_process", fake_cli)
    process_job(app.extensions["settings"], sessions, job, lambda: None, threading.Event())
    assert not (job_dir(app.extensions["settings"], job.id) / "transcript.html").exists()


def test_silent_subprocess_keeps_heartbeat(tmp_path):
    ticks = []
    code = run_process([sys.executable, "-c", "import time; time.sleep(3.1)"], tmp_path / "log",
                       lambda: ticks.append(1), threading.Event(), 10)
    assert code == 0 and len(ticks) >= 2


def test_subprocess_timeout_terminates_process(tmp_path):
    with pytest.raises(TranscriptionError, match="Bearbeitungszeit"):
        run_process([sys.executable, "-c", "import time; time.sleep(60)"], tmp_path / "log",
                    lambda: None, threading.Event(), 0)
