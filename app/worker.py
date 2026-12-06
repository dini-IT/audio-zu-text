# SPDX-License-Identifier: AGPL-3.0-only
import logging
import os
import shutil
import signal
import sys
import threading
import uuid
from pathlib import Path

from sqlalchemy import create_engine, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import sessionmaker

from .config import Settings
from .import_audio import import_audio
from .youtube import SOURCES as YOUTUBE_SOURCES
from .youtube_import import import_youtube
from .m365_auth import M365Error
from .models import Job, Transcript, Worker, utcnow
from .noscribe import TranscriptionError, command_for, run_process, transcript_text
from .queue import claim_job, finish_cancellation, recover_stale_jobs
from .storage import job_dir
from .webhooks import enqueue_webhook

logger = logging.getLogger(__name__)


def process_job(settings, sessions, job, tick, stop_event):
    directory = job_dir(settings, job.id)
    attempt = directory / "attempts" / str(job.attempts)
    attempt.mkdir(parents=True, exist_ok=True)
    output = attempt / "transcript.html"

    def heartbeat():
        tick()
        with sessions.begin() as session:
            updated = session.execute(update(Job).where(Job.id == job.id, Job.status.in_(["running", "importing"]),
                Job.lease_token == job.lease_token).values(heartbeat_at=utcnow())).rowcount
            if not updated:
                raise TranscriptionError("Der Auftrag wurde bereits von einem anderen Worker übernommen.")

    try:
        original = directory / ("original" + job.extension)
        if job.source in YOUTUBE_SOURCES.values() and not job.imported_at:
            import_youtube(settings, sessions, job, original, attempt, heartbeat, stop_event)
        else:
            import_audio(settings, sessions, job, original, attempt, heartbeat, stop_event)
        command = command_for(job, original, output)
        code = run_process(command, attempt / "processing.log", heartbeat, stop_event, settings.job_timeout)
        # Upstream's outer __main__ exception handler can exit with code zero.
        # Its headless success message is therefore part of our pinned contract.
        success = "Transcription completed successfully!" in (attempt / "processing.log").read_text(encoding="utf-8", errors="replace")
        if code != 0 or not success or not output.is_file() or output.stat().st_size == 0:
            raise TranscriptionError("noScribe konnte die Aufnahme nicht transkribieren. Details stehen im Protokoll.")
        # A noScribe exception can leave partial output behind; only publish after
        # a successful CLI exit AND a valid document while we still own the lease.
        content = output.read_text(encoding="utf-8")
        if "</html>" not in content.lower():
            raise TranscriptionError("noScribe hat kein vollständiges Transkript geschrieben.")
        text_output = attempt / "transcript.txt"
        text_output.write_text(transcript_text(output), encoding="utf-8")
        with sessions.begin() as session:
            current = session.scalar(select(Job).where(Job.id == job.id).with_for_update())
            if current.status != "running" or current.lease_token != job.lease_token:
                return
            for suffix in ("html", "txt"):
                temporary = directory / ("transcript." + suffix + ".tmp")
                shutil.copyfile(attempt / ("transcript." + suffix), temporary)
                os.replace(temporary, directory / ("transcript." + suffix))
            statement = insert(Transcript).values(job_id=job.id, html_content=content,
                                                  text_content=text_output.read_text(encoding="utf-8"))
            session.execute(statement.on_conflict_do_update(index_elements=[Transcript.job_id],
                set_={"html_content": statement.excluded.html_content,
                      "text_content": statement.excluded.text_content, "created_at": utcnow()}))
            current.status, current.error = "completed", None
            current.finished_at, current.lease_token = utcnow(), None
            enqueue_webhook(session, current)
    except Exception as exc:
        # run_process has already terminated and reaped its process group here.
        if finish_cancellation(sessions, job.id, job.lease_token):
            logger.info("Transkription abgebrochen: %s", job.id)
            return
        logger.exception("Transkription fehlgeschlagen: %s", job.id)
        message = str(exc) if isinstance(exc, (TranscriptionError, M365Error)) else "Bei der Verarbeitung ist ein Fehler aufgetreten. Bitte prüfe das Protokoll."
        with (attempt / "processing.log").open("a", encoding="utf-8") as log:
            log.write(f"\nWorker: {type(exc).__name__}: {exc}\n")
        with sessions.begin() as session:
            failed = session.scalar(update(Job).where(Job.id == job.id, Job.lease_token == job.lease_token,
                            Job.status.in_(["running", "importing"])).values(status="failed", error=message,
                            finished_at=utcnow(), lease_token=None).returning(Job))
            if failed:
                enqueue_webhook(session, failed)
    finally:
        # Cancellation can kill the runner before its own cleanup.
        (attempt / "inference.wav").unlink(missing_ok=True)
        # Handles cancellation racing with a successful child exit, before the
        # final row lock. Partial output is never published after a request.
        finish_cancellation(sessions, job.id, job.lease_token)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings.from_env()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    sessions = sessionmaker(engine, expire_on_commit=False)
    stop_event = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop_event.set())
    worker_id = str(uuid.uuid4())
    state = "starting"

    def tick():
        with sessions.begin() as session:
            statement = insert(Worker).values(id=worker_id, state=state, heartbeat_at=utcnow())
            session.execute(statement.on_conflict_do_update(index_elements=[Worker.id],
                            set_={"state": state, "heartbeat_at": utcnow()}))
        Path("/tmp/worker-heartbeat").touch()

    tick()
    recover_stale_jobs(sessions, settings.lease_seconds)
    log_path = settings.data_dir / "model-setup.log"
    code = run_process([sys.executable, "-u", "-m", "app.prepare_models"], log_path,
                       tick, stop_event, timeout=7200)
    if code != 0:
        logger.error("Modellvorbereitung fehlgeschlagen: %s", log_path.read_text()[-4000:])
        raise SystemExit(1)
    state = "ready"
    logger.info("noScribe-Worker bereit. Modell: %s", settings.model)
    try:
        while not stop_event.is_set():
            tick()
            recover_stale_jobs(sessions, settings.lease_seconds)
            job = claim_job(sessions)
            if job:
                process_job(settings, sessions, job, tick, stop_event)
            else:
                stop_event.wait(3)
    finally:
        with sessions.begin() as session:
            session.execute(update(Worker).where(Worker.id == worker_id).values(state="stopped"))
        engine.dispose()


if __name__ == "__main__":
    main()
