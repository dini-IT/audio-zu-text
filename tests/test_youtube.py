# SPDX-License-Identifier: AGPL-3.0-only
import json
import sys
import threading
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import youtube_capture
from app.models import Job, Transcript
from app.progress import ProgressWriter
from app.queue import claim_job
from app.services import JobService, ServiceError
from app.storage import job_dir
from app.worker import process_job
from app.youtube import create_youtube_job, video_id
from conftest import sign_in
from test_auth import new_user

ID = "AbCdEf_1234"
URL = f"https://www.youtube.com/watch?v={ID}"


@pytest.mark.parametrize("url", [URL, f"https://youtu.be/{ID}?t=10", f"https://youtube.com/live/{ID}?si=test",
                                 f"https://m.youtube.com/shorts/{ID}", URL + "&list=a"])
def test_single_video(url):
    assert video_id(url) == ID


@pytest.mark.parametrize("url", ["", None, "file:///tmp/a", "https://youtube.com.evil.invalid/watch?v=" + ID,
                                 "https://youtube.com@localhost/watch?v=" + ID,
                                 "https://youtube.com:444/watch?v=" + ID, "http://youtu.be/" + ID,
                                 "https://youtube.com/@church/live", URL + "&v=other", URL + "%0a",
                                 "https://www.youtube.com/playlist?list=abc"])
def test_rejects_links_outside_single_youtube_video(url):
    with pytest.raises(ServiceError):
        video_id(url)


def test_transcription_views_link_to_each_other_and_show_the_selected_form(app, client, token):
    assert 'href="/youtube">YouTube-Link eingeben</a>' in client.get("/").text
    assert client.post("/erste-schritte/abschliessen", data={"csrf_token": token}).status_code == 303
    recordings = client.get("/").text
    youtube = client.get("/youtube").text
    assert "Aus Microsoft 365" not in recordings
    assert "Aus Microsoft 365" not in youtube
    assert 'href="/" aria-current="page">Meine Aufnahmen</a>' in recordings
    assert 'href="/youtube">YouTube</a>' in recordings
    assert 'id="upload-form"' in recordings and 'id="youtube-mode"' not in recordings
    assert 'href="/">Meine Aufnahmen</a>' in youtube
    assert 'href="/youtube" aria-current="page">YouTube</a>' in youtube
    assert 'action="/jobs/youtube"' in youtube and 'id="upload-form"' not in youtube
    assert 'value="after_stream"' in youtube and 'value="live_preview"' in youtube
    assert app.test_client().get("/youtube").location.endswith("/auth/login")


@pytest.mark.parametrize(("choice", "source", "phase"), [
    ("after_stream", "youtube", "recording"), ("live_preview", "youtube_live", "live_transcribing")])
def test_ui_modes_private_preview_and_cancel(app, client, token, choice, source, phase):
    page = client.get("/youtube")
    assert page.status_code == 200
    assert 'id="youtube-mode"' in page.text
    assert client.post("/jobs/youtube", data={"url": URL}).status_code == 400
    response = client.post("/jobs/youtube", data={"url": URL, "mode": choice, "csrf_token": token})
    assert response.status_code == 303
    sessions = app.extensions["sessions"]
    job = claim_job(sessions)
    assert (job.source, job.status, job.source_url) == (source, "importing", URL)
    directory = job_dir(app.extensions["settings"], job.id) / "attempts" / str(job.attempts)
    directory.mkdir(parents=True)
    writer = ProgressWriter(directory / "progress.json", job.lease_token)
    writer.stage, writer.percent = phase, None
    if choice == "live_preview":
        writer.append("Beginn der Predigt.")
    writer.write(force=True)
    status_url = f"/api/jobs/{job.id}"
    progress = client.get(status_url).json["job"]["progress"]
    assert (progress["stage"], progress["text"], progress["percent"]) == (phase, writer.text, None)
    assert "YouTube" in client.get(response.location).text
    outsider = sign_in(app.test_client(), new_user(app))
    assert outsider.get(status_url).status_code == 404
    assert client.get(response.location + "/files/txt").status_code == 404
    client.post(response.location + "/cancel", data={"csrf_token": token})
    assert client.get(status_url).json["job"]["status"] == "cancelling"


def test_idempotent_creation(app):
    service = JobService(app.extensions["settings"], app.extensions["sessions"], app.config["TEST_USER"].id)
    job = create_youtube_job(service, URL, idempotency_key="test")
    assert create_youtube_job(service, f"https://youtu.be/{ID}", idempotency_key="test").id == job.id
    with pytest.raises(ServiceError, match="anderen Eingaben"):
        create_youtube_job(service, URL, "live_preview", idempotency_key="test")
    with pytest.raises(ServiceError):
        create_youtube_job(service, URL, "both")


def args_for(tmp_path, source="youtube"):
    return SimpleNamespace(attempt=tmp_path, url=URL, language="de", model="small",
                           lease="test-lease", mode=source, limit=1024 ** 2)


def media_source(monkeypatch, args, audio, *, duration=1, live=False, exit_code=0):
    metadata = {"id": ID, "title": "Testbeitrag", "duration": duration, "is_live": live}
    (args.attempt / "youtube.json").write_text(json.dumps(metadata))
    fixture = args.attempt / "sample.wav"
    fixture.write_bytes(audio)
    monkeypatch.setattr(youtube_capture, "downloader", lambda *_: [
        sys.executable, "-c", "import sys; sys.stdout.buffer.write(open(sys.argv[1],'rb').read()); sys.exit(int(sys.argv[2]))",
        str(fixture), str(exit_code)])


def test_archived_stream_uses_complete_audio_even_in_live_mode(tmp_path, audio_bytes, monkeypatch):
    args = args_for(tmp_path, "youtube_live")
    media_source(monkeypatch, args, audio_bytes)
    youtube_capture.capture(args)
    with wave.open(str(tmp_path / "source.part"), "rb") as wav:
        assert wav.getframerate() == 16000 and wav.getnframes() == 16000
    assert not (tmp_path / "progress.json").exists()


@pytest.mark.parametrize(("duration", "limit", "exit_code", "message"), [
    (1, 10000, 0, "Aufnahmegrösse"), (1000, 256 * 1024 ** 2, 0, "unvollständig"),
    (1, 1024 ** 2, 1, "vollständige Tonspur")])
def test_capture_rejects_truncated_or_oversized_audio(tmp_path, audio_bytes, monkeypatch, duration, limit, exit_code, message):
    args = args_for(tmp_path)
    args.limit = limit
    media_source(monkeypatch, args, audio_bytes, duration=duration, exit_code=exit_code)
    with pytest.raises(youtube_capture.CaptureError, match=message):
        youtube_capture.capture(args)


def test_after_stream_records_without_preview(tmp_path, audio_bytes, monkeypatch):
    args = args_for(tmp_path)
    media_source(monkeypatch, args, audio_bytes, live=True)
    youtube_capture.capture(args)
    progress = json.loads((tmp_path / "progress.json").read_text())
    assert (progress["stage"], progress["percent"], progress["text"]) == ("recording", None, "")


def test_live_reader_emits_text_before_end_and_keeps_audio_order(tmp_path):
    path = tmp_path / "source.part"
    progress = ProgressWriter(tmp_path / "progress.json", "lease")
    progress.stage, progress.percent = "live_transcribing", None
    recognized = threading.Event()
    finished = threading.Event()
    parts = []

    def recognize(pcm):
        parts.append(pcm)
        if len(parts) == 2:
            recognized.set()
        if len(parts) == 3:
            raise EOFError
        return [str(len(parts))]

    def run():
        with pytest.raises(EOFError):
            youtube_capture.transcribe_windows(path, progress, recognize, window_bytes=8)
        finished.set()

    with path.open("wb", buffering=0) as dest, wave.open(dest, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframesraw(b"a" * 8 + b"b" * 8)
        reader = threading.Thread(target=run, daemon=True)
        reader.start()
        assert recognized.wait(3) and not finished.is_set()
        assert "1" in json.loads(progress.path.read_text())["text"]
        wav.writeframesraw(b"c" * 8)
        reader.join(3)
    assert finished.is_set() and parts == [b"a" * 8, b"b" * 8, b"c" * 8]


def test_worker_publishes_only_complete_import_and_reuses_it_on_retry(app, client, token, audio_bytes, monkeypatch):
    client.post("/jobs/youtube", data={"url": URL, "csrf_token": token})
    settings, sessions = app.extensions["settings"], app.extensions["sessions"]
    job = claim_job(sessions)
    imports = []
    def capture(command, log, *args):
        imports.append(command)
        Path(log).write_text("")
        (Path(log).parent / "source.part").write_bytes(audio_bytes)
        (Path(log).parent / "youtube.json").write_text(json.dumps({"title": "Predigt"}))
        return 0

    def transcribe(command, log, *args):
        Path(command[5]).write_text("<html><body>Heute ist Sonntag.</body></html>")
        Path(log).write_text("Transcription completed successfully!")
        return 0

    monkeypatch.setattr("app.youtube_import.run_process", capture)
    monkeypatch.setattr("app.worker.run_process", transcribe)
    process_job(settings, sessions, job, lambda: None, threading.Event())
    with sessions.begin() as db:
        stored = db.get(Job, job.id)
        assert stored.status == "completed" and stored.filename == "Predigt.wav"
        assert stored.duration_seconds == 1 and stored.imported_at and stored.audio_sha256
        assert "Sonntag" in db.get(Transcript, job.id).text_content
        stored.status = "failed"
    client.post(f"/jobs/{job.id}/retry", data={"csrf_token": token})
    retry = claim_job(sessions)
    assert retry.status == "running"
    process_job(settings, sessions, retry, lambda: None, threading.Event())
    assert len(imports) == 1


def test_live_preview_failure_preserves_the_recording(tmp_path, audio_bytes, monkeypatch):
    args = args_for(tmp_path, "youtube_live")
    media_source(monkeypatch, args, audio_bytes, live=True)
    def cannot_start(_):
        raise OSError("preview unavailable")
    monkeypatch.setattr(youtube_capture, "preview_command", cannot_start)
    youtube_capture.capture(args)
    assert json.loads((tmp_path / "progress.json").read_text())["stage"] == "preview_interrupted"
    with wave.open(str(tmp_path / "source.part"), "rb") as wav:
        assert wav.getnframes() == 16000


def test_cancel_during_youtube_capture_discards_partial_audio(app, client, token, monkeypatch):
    response = client.post("/jobs/youtube", data={"url": URL, "csrf_token": token})
    settings, sessions = app.extensions["settings"], app.extensions["sessions"]
    job = claim_job(sessions)
    def interrupt(command, log, heartbeat, *_):
        (Path(log).parent / "source.part").write_bytes(b"incomplete")
        client.post(response.location + "/cancel", data={"csrf_token": token})
        heartbeat()
        pytest.fail("A cancelled import cannot publish its files")

    monkeypatch.setattr("app.youtube_import.run_process", interrupt)
    process_job(settings, sessions, job, lambda: None, threading.Event())
    directory = job_dir(settings, job.id)
    assert not list(directory.rglob("source.part")) and not (directory / "original.wav").exists()
    with sessions() as db:
        assert db.get(Job, job.id).status == "cancelled"
        assert db.get(Transcript, job.id) is None


def test_xml_is_rejected_by_the_youtube_decoder(tmp_path, monkeypatch):
    args = args_for(tmp_path)
    media_source(monkeypatch, args, b'<?xml version="1.0"?><MPD/>', live=True)
    with pytest.raises(youtube_capture.CaptureError):
        youtube_capture.capture(args)
    assert not (tmp_path / "source.part").exists()
    assert not (tmp_path / "progress.json").exists()
