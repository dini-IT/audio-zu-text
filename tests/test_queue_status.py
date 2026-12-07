# SPDX-License-Identifier: AGPL-3.0-only
import uuid
from datetime import timedelta

import pytest

from app.api_tokens import issue_token
from app.models import EntraIdentity, Job, User, Worker, utcnow
from app.queue import claim_job
from app.queue_status import queue_status
from conftest import TENANT


@pytest.fixture
def queue_data(app, monkeypatch):
    now = utcnow()
    monkeypatch.setattr("app.queue_status.utcnow", lambda: now)
    sessions = app.extensions["sessions"]
    with sessions.begin() as db:
        other = User(entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())), display_name="Private other user",
                     username="private@example.test", role="user")
        db.add(other)
        db.flush()

    def add(**values):
        defaults = dict(owner_id=app.config["TEST_USER"].id, filename="own.wav", extension=".wav",
                        size_bytes=32000, duration_seconds=600, language="de", speakers="none",
                        model="large-v3-turbo", status="queued", created_at=now)
        defaults.update(values)
        with sessions.begin() as db:
            job = Job(**defaults)
            db.add(job)
        return job

    def workers(count=1, **values):
        with sessions.begin() as db:
            db.add_all([Worker(id=f"worker-{i}", state=values.get("state", "ready"),
                               heartbeat_at=values.get("heartbeat_at", now)) for i in range(count)])

    def history(count=3, **values):
        for i in range(count):
            defaults = dict(status="completed", started_at=now - timedelta(hours=2, minutes=i),
                            finished_at=now - timedelta(hours=2, minutes=i) + timedelta(seconds=600))
            defaults.update(values)
            add(**defaults)

    return now, sessions, other, add, workers, history


def test_position_matches_worker_order_and_does_not_expose_other_jobs(app, client, queue_data):
    now, sessions, other, add, workers, history = queue_data
    workers()
    add(owner_id=other.id, filename="private-secret.wav", created_at=now - timedelta(minutes=3))
    add(owner_id=other.id, remote_url_ciphertext="private-token", created_at=now - timedelta(minutes=4))
    add(owner_id=None, legacy_unassigned=True, created_at=now - timedelta(minutes=5))
    own = add()
    response = client.get("/api/jobs")
    assert response.json["total"] == 1
    job = response.json["jobs"][0]
    assert job["queue"]["position"] == 2
    assert job["queue"]["wait_max_seconds"] is None  # no runtime history for the first job
    for private in ["private-secret", "private-token", str(other.id), other.username]:
        assert private not in response.text
    assert client.get(f"/jobs/{own.id}").status_code == 200
    assert "Position 2" in client.get(f"/jobs/{own.id}").text
    assert claim_job(sessions).owner_id == other.id
    assert client.get(f"/api/jobs/{own.id}").json["job"]["queue"]["position"] == 1


def test_tied_creation_times_use_the_same_order_as_worker(queue_data):
    now, sessions, other, add, workers, history = queue_data
    workers()
    second = add(id=uuid.UUID(int=2))
    first = add(id=uuid.UUID(int=1))
    summaries = queue_status(sessions, [second, first])
    assert summaries[first.id]["position"] == 1
    assert summaries[second.id]["position"] == 2
    assert claim_job(sessions).id == first.id


def test_estimate_includes_running_remainder_and_predecessors_not_own_duration(queue_data):
    now, sessions, other, add, workers, history = queue_data
    workers()
    history()
    add(status="running", started_at=now - timedelta(seconds=120), heartbeat_at=now, owner_id=other.id)
    add(duration_seconds=300, created_at=now - timedelta(seconds=1))
    own = add(duration_seconds=7200)
    info = queue_status(sessions, [own])[own.id]
    assert info["position"] == 2
    assert info["estimate_state"] == "estimated"
    assert (info["wait_min_seconds"], info["wait_max_seconds"]) == (510, 1230)
    assert info["wait_label"] == "Start in ca. 8–21 Min."
    later = queue_status(sessions, [own], now=now + timedelta(seconds=20))[own.id]
    assert (later["wait_min_seconds"], later["wait_max_seconds"]) == (490, 1210)


@pytest.mark.parametrize("change", [{"model": "small"}, {"speakers": "auto"}, {"duration_seconds": 0}])
def test_missing_comparable_history_or_duration_is_unknown(queue_data, change):
    now, sessions, other, add, workers, history = queue_data
    workers()
    history()
    add(created_at=now - timedelta(seconds=1), **change)
    own = add()
    info = queue_status(sessions, [own])[own.id]
    assert info["position"] == 2 and info["estimate_state"] == "unknown"
    assert info["wait_min_seconds"] is None and info["wait_max_seconds"] is None


@pytest.mark.parametrize("values", [
    {"count": 2}, {"duration_seconds": 10}, {"status": "failed"},
    {"finished_at": utcnow() - timedelta(days=40)},
])
def test_sparse_short_failed_or_old_samples_do_not_create_estimates(queue_data, values):
    now, sessions, other, add, workers, history = queue_data
    workers()
    history(**values)
    add(created_at=now - timedelta(seconds=1))
    own = add()
    assert queue_status(sessions, [own])[own.id]["estimate_state"] == "unknown"


def test_history_excludes_cloud_download_time(queue_data):
    now, sessions, other, add, workers, history = queue_data
    workers()
    history(started_at=now - timedelta(minutes=50), imported_at=now - timedelta(minutes=20),
            finished_at=now - timedelta(minutes=10))
    add(created_at=now - timedelta(seconds=1))
    own = add()
    info = queue_status(sessions, [own])[own.id]
    assert (info["wait_min_seconds"], info["wait_max_seconds"]) == (420, 900)


@pytest.mark.parametrize("state", ["starting", "stopped", "expired", "missing"])
def test_no_ready_worker_keeps_position_without_promising_a_start(queue_data, state):
    now, sessions, other, add, workers, history = queue_data
    if state != "missing":
        workers(state="ready" if state == "expired" else state,
                heartbeat_at=now - timedelta(minutes=2) if state == "expired" else now)
    own = add()
    info = queue_status(sessions, [own])[own.id]
    assert info["position"] == 1 and info["estimate_state"] == "worker_unavailable"
    assert info["wait_max_seconds"] is None


@pytest.mark.parametrize("state", ["running", "importing", "stale"])
def test_overdue_importing_or_stale_predecessor_has_no_false_countdown(queue_data, state):
    now, sessions, other, add, workers, history = queue_data
    workers()
    history()
    add(status="running" if state == "stale" else state,
        started_at=now - timedelta(hours=1),
        heartbeat_at=now - timedelta(minutes=5) if state == "stale" else now)
    own = add()
    info = queue_status(sessions, [own])[own.id]
    assert info["position"] == 1 and info["wait_max_seconds"] is None


def test_idle_worker_starts_without_runtime_history_and_imports_have_no_rank(queue_data):
    now, sessions, other, add, workers, history = queue_data
    workers()
    pending = add(remote_url_ciphertext="private-token")
    own = add()
    summaries = queue_status(sessions, [pending, own])
    assert summaries[pending.id]["position"] is None
    assert summaries[pending.id]["estimate_state"] == "import_pending"
    assert summaries[own.id]["position"] == 1
    assert summaries[own.id]["wait_max_seconds"] == 0
    assert summaries[own.id]["wait_label"] == "Start in Kürze"


def test_two_workers_use_free_capacity_and_then_the_next_available_worker(queue_data):
    now, sessions, other, add, workers, history = queue_data
    workers(2)
    history()
    add(status="running", started_at=now - timedelta(seconds=120), heartbeat_at=now)
    first = add(duration_seconds=300, created_at=now - timedelta(seconds=1))
    second = add()
    info = queue_status(sessions, [first, second])
    assert info[first.id]["wait_max_seconds"] == 0
    assert (info[second.id]["wait_min_seconds"], info[second.id]["wait_max_seconds"]) == (210, 450)


def test_unknown_busy_worker_does_not_hide_an_idle_worker(queue_data):
    now, sessions, other, add, workers, history = queue_data
    workers(2)
    add(status="running", started_at=now - timedelta(seconds=120), heartbeat_at=now)
    first = add(created_at=now - timedelta(seconds=1))
    second = add()
    info = queue_status(sessions, [first, second])
    assert info[first.id]["wait_max_seconds"] == 0
    assert info[second.id]["wait_max_seconds"] is None


def test_queue_summary_disappears_on_start_and_other_users_remain_private(app, client, queue_data):
    now, sessions, other, add, workers, history = queue_data
    workers()
    private = add(owner_id=other.id)
    own = add(created_at=now - timedelta(seconds=1))
    assert client.get(f"/api/jobs/{private.id}").status_code == 404
    raw, _ = issue_token(app.extensions["settings"], sessions, app.config["TEST_USER"], "Queue test")
    headers = {"Authorization": "Bearer " + raw}
    result = app.test_client().get(f"/api/v1/jobs/{own.id}", headers=headers)
    assert result.json["job"]["queue"]["position"] == 1
    assert app.test_client().get(f"/api/v1/jobs/{private.id}", headers=headers).status_code == 404
    assert claim_job(sessions).id == own.id
    assert client.get(f"/api/jobs/{own.id}").json["job"]["queue"] is None
    assert app.test_client().get(f"/api/v1/jobs/{own.id}", headers=headers).json["job"]["queue"] is None


def test_mcp_status_and_list_include_queue_summary(app, queue_data):
    from test_mcp import credential, http_server, rpc
    now, sessions, other, add, workers, history = queue_data
    workers()
    own = add()
    raw, _ = credential(app)
    with http_server(app) as settings:
        response = rpc(settings, raw, "tools/call", {"name": "get_transcription_status", "arguments": {"job_id": str(own.id)}})
        assert response.json()["result"]["structuredContent"]["job"]["queue"]["position"] == 1
        response = rpc(settings, raw, "tools/call", {"name": "list_transcriptions", "arguments": {}})
        assert response.json()["result"]["structuredContent"]["jobs"][0]["queue"]["wait_max_seconds"] == 0
