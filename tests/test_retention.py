# SPDX-License-Identifier: AGPL-3.0-only
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import EntraIdentity, AuditEvent, Job, RetentionSettings, Transcript, User, WebhookDelivery, utcnow
from app.retention import purge_expired
from app.storage import job_dir
from conftest import TENANT


@pytest.fixture
def recordings(app):
    now = utcnow()
    sessions, settings = app.extensions["sessions"], app.extensions["settings"]
    owner = app.config["TEST_USER"]

    def add(age=10, **values):
        fields = dict(owner_id=owner.id, filename="recording.wav", extension=".wav", size_bytes=100,
                      duration_seconds=60, language="de", speakers="none", model="small", status="completed",
                      created_at=now - timedelta(days=100), finished_at=now - timedelta(days=age))
        fields.update(values)
        with sessions.begin() as db:
            job = Job(**fields)
            db.add(job)
            db.flush()
            db.add(Transcript(job_id=job.id, text_content="private text", html_content="<html>private</html>"))
        directory = job_dir(settings, job.id)
        directory.mkdir(parents=True)
        (directory / "original.wav").write_bytes(b"private audio")
        attempt = directory / "attempts" / "1"
        attempt.mkdir(parents=True)
        (attempt / "progress.json").write_text('"private preview"')
        (attempt / "processing.log").write_text("private log")
        return job

    def policy(personal=None, central=None):
        with sessions.begin() as db:
            db.get(User, owner.id).retention_days = personal
            db.get(RetentionSettings, 1).days = central

    return now, sessions, settings, add, policy


def test_retention_is_disabled_by_default(recordings):
    now, sessions, settings, add, policy = recordings
    job = add(age=100)
    assert purge_expired(settings, sessions, now=now) == 0
    assert (job_dir(settings, job.id) / "original.wav").is_file()
    with sessions() as db:
        assert db.get(Transcript, job.id) is not None


@pytest.mark.parametrize("personal,central,age,deleted", [
    (7, None, 7, True), (None, 30, 30, True), (7, 30, 10, True),
    (90, 30, 31, True), (7, 30, 6, False), (None, None, 100, False),
])
def test_shortest_policy_applies_from_end_of_processing(recordings, personal, central, age, deleted):
    now, sessions, settings, add, policy = recordings
    policy(personal, central)
    job = add(age=age)
    assert purge_expired(settings, sessions, now=now) == int(deleted)
    with sessions() as db:
        assert (db.get(Job, job.id) is None) == deleted
        assert (db.get(Transcript, job.id) is None) == deleted
    assert job_dir(settings, job.id).exists() != deleted


@pytest.mark.parametrize("status", ["queued", "importing", "running", "cancelling"])
def test_retention_never_deletes_active_or_waiting_jobs(recordings, status):
    now, sessions, settings, add, policy = recordings
    policy(1, 1)
    job = add(age=30, status=status)
    assert purge_expired(settings, sessions, now=now) == 0
    assert job_dir(settings, job.id).is_dir()


@pytest.mark.parametrize("status", ["completed", "failed", "cancelled"])
def test_purge_removes_files_transcripts_and_webhook_records(recordings, status):
    now, sessions, settings, add, policy = recordings
    policy(1)
    job = add(status=status)
    with sessions.begin() as db:
        db.add(WebhookDelivery(job_id=job.id, job_attempt=0, payload='{"private":"payload"}',
            url_ciphertext="private-url", secret_ciphertext="private-secret", status="pending"))
    assert purge_expired(settings, sessions, now=now) == 1
    with sessions() as db:
        assert db.get(Job, job.id) is None and db.get(Transcript, job.id) is None
        assert db.scalar(select(WebhookDelivery).where(WebhookDelivery.job_id == job.id)) is None
    assert not job_dir(settings, job.id).exists()


def test_personal_retention_does_not_delete_other_users_recordings(app, recordings):
    now, sessions, settings, add, policy = recordings
    with sessions.begin() as db:
        other = User(entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())), display_name="Other", username="other@example.test")
        db.add(other)
        db.flush()
    policy(1)
    own, private = add(), add(owner_id=other.id)
    assert purge_expired(settings, sessions, now=now) == 1
    with sessions() as db:
        assert db.get(Job, own.id) is None and db.get(Job, private.id) is not None


def test_central_policy_includes_other_users_and_legacy_recordings(app, recordings):
    now, sessions, settings, add, policy = recordings
    with sessions.begin() as db:
        other = User(entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())), display_name="Other", username="other@example.test")
        db.add(other)
        db.flush()
    policy(central=1)
    jobs = [add(owner_id=other.id), add(owner_id=None, legacy_unassigned=True)]
    assert purge_expired(settings, sessions, now=now) == 2
    assert all(not job_dir(settings, job.id).exists() for job in jobs)


def test_missing_finish_time_or_active_lease_prevents_deletion(recordings):
    now, sessions, settings, add, policy = recordings
    policy(1)
    jobs = [add(finished_at=None), add(lease_token=uuid.uuid4())]
    assert purge_expired(settings, sessions, now=now) == 0
    assert all(job_dir(settings, job.id).exists() for job in jobs)


def test_retry_after_candidate_selection_preserves_recording(recordings):
    now, sessions, settings, add, policy = recordings
    policy(1)
    job = add(status="cancelled")
    def retry():
        with sessions.begin() as db:
            db.get(Job, job.id).status = "queued"
    assert purge_expired(settings, sessions, now=now, tick=retry) == 0
    assert job_dir(settings, job.id).is_dir()


def test_missing_directory_is_safe_to_finish_cleanup(recordings):
    import shutil
    now, sessions, settings, add, policy = recordings
    policy(1)
    job = add()
    shutil.rmtree(job_dir(settings, job.id))
    assert purge_expired(settings, sessions, now=now) == 1
    with sessions() as db:
        assert db.get(Job, job.id) is None


def test_policy_is_rechecked_before_deleting_each_candidate(recordings):
    now, sessions, settings, add, policy = recordings
    policy(1)
    job = add()
    assert purge_expired(settings, sessions, now=now, tick=lambda: policy(None)) == 0
    assert job_dir(settings, job.id).is_dir()


def test_locked_job_is_skipped_and_cleanup_can_retry(recordings):
    now, sessions, settings, add, policy = recordings
    policy(1)
    job = add()
    with sessions.begin() as db:
        db.scalar(select(Job).where(Job.id == job.id).with_for_update())
        assert purge_expired(settings, sessions, now=now) == 0
    assert purge_expired(settings, sessions, now=now) == 1


def test_filesystem_failure_keeps_database_for_retry(recordings, monkeypatch):
    now, sessions, settings, add, policy = recordings
    policy(1)
    job = add()
    with monkeypatch.context() as context:
        def fail(path):
            raise PermissionError("test filesystem failure")
        context.setattr("app.retention.shutil.rmtree", fail)
        assert purge_expired(settings, sessions, now=now) == 0
    with sessions() as db:
        assert db.get(Job, job.id) and db.get(Transcript, job.id)
    assert purge_expired(settings, sessions, now=now) == 1


def test_symlink_is_never_followed(recordings, tmp_path):
    import shutil
    now, sessions, settings, add, policy = recordings
    policy(1)
    job = add()
    directory = job_dir(settings, job.id)
    shutil.rmtree(directory)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    directory.symlink_to(outside, target_is_directory=True)
    assert purge_expired(settings, sessions, now=now) == 0
    assert (outside / "keep.txt").read_text() == "keep"


def test_settings_require_confirmation_csrf_and_admin_for_global(app, client, token):
    sessions = app.extensions["sessions"]
    page = client.get("/settings/retention")
    assert page.status_code == 200 and "automatische Löschung ist ausgeschaltet" in page.text
    assert client.post("/settings/retention/personal", data={"days": "22", "confirm": "delete-expired"}).status_code == 400
    assert client.post("/settings/retention/personal", data={"days": "22", "csrf_token": token}).status_code == 400
    assert client.post("/settings/retention/personal", data={"days": "22", "confirm": "delete-expired", "csrf_token": token}).status_code == 303
    assert client.post("/settings/retention/global", data={"days": "7", "confirm": "delete-expired", "csrf_token": token}).status_code == 303
    assert "7 Tage nach Ende" in client.get("/settings/retention").text
    with sessions() as db:
        assert db.get(User, app.config["TEST_USER"].id).retention_days == 22
        assert db.get(RetentionSettings, 1).days == 7
        assert len(db.scalars(select(AuditEvent).where(AuditEvent.action.like("retention_%"))).all()) == 2
    assert client.post("/settings/retention/personal", data={"days": "", "csrf_token": token}).status_code == 303
    assert "7 Tage nach Ende" in client.get("/settings/retention").text
    with sessions.begin() as db:
        db.get(User, app.config["TEST_USER"].id).role = "user"
    assert '<h2>Zentrale Höchstfrist</h2>' not in client.get("/settings/retention").text
    assert client.post("/settings/retention/global", data={"days": "", "csrf_token": token}).status_code == 403


@pytest.mark.parametrize("value", ["0", "-1", "1.5", "3651", "abc"])
def test_invalid_retention_does_not_change_policy(app, client, token, value):
    assert client.post("/settings/retention/personal", data={"days": value, "confirm": "delete-expired", "csrf_token": token}).status_code == 400
    with app.extensions["sessions"]() as db:
        assert db.get(User, app.config["TEST_USER"].id).retention_days is None
