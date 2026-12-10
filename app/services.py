# SPDX-License-Identifier: AGPL-3.0-only
"""Application operations shared by Flask, MCP and import workers."""
import hashlib
import json
import logging
import re
import shutil
import uuid
from pathlib import Path

from sqlalchemy import func, select, text

from .models import Job, Transcript, User, WebhookDelivery, utcnow
from .storage import ALLOWED_EXTENSIONS, job_dir, probe_audio
from .transcription_models import MODEL_REPOSITORIES
from .queue_status import queue_status
from .webhooks import enqueue_webhook

logger = logging.getLogger(__name__)
LANGUAGES = {"auto": "Automatisch erkennen", "de": "Deutsch", "en": "Englisch", "fr": "Französisch", "it": "Italienisch", "es": "Spanisch", "pt": "Portugiesisch", "nl": "Niederländisch", "tr": "Türkisch", "uk": "Ukrainisch"}
SPEAKERS = {"none": "Eine Person / ausgeschaltet", "auto": "Automatisch erkennen", "2": "2 Personen", "3": "3 Personen", "4": "4 Personen"}


class ServiceError(Exception):
    def __init__(self, message, status=400, code="invalid_input"):
        super().__init__(message)
        self.status, self.code = status, code


def selected_model(settings, model=None):
    if model is None:
        return settings.model
    if model not in MODEL_REPOSITORIES:
        raise ServiceError("Bitte large-v3-turbo (Standard) oder small (schnell) wählen.",
                           400, "invalid_model")
    return model


def options(filename, language, speakers):
    filename = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    extension = Path(filename).suffix.lower()
    if not filename or len(filename) > 255 or extension not in ALLOWED_EXTENSIONS:
        raise ServiceError("Bitte eine Audiodatei mit unterstützter Dateiendung angeben.")
    if language not in LANGUAGES or speakers not in SPEAKERS:
        raise ServiceError("Bitte wähle eine gültige Sprache und Sprecheroption.")
    return filename, extension


def fingerprint(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def request_identity(owner_id, key, operation):
    if key is None:
        return None
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", key):
        raise ServiceError("Idempotency-Key: 1–128 Buchstaben, Ziffern oder _.:- erforderlich.")
    return fingerprint([operation, str(owner_id), key])


def existing_request(db, key, digest, *, legacy_digest=None, model=None):
    if not key:
        return None
    lock = int.from_bytes(bytes.fromhex(key)[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock})
    job = db.scalar(select(Job).where(Job.request_key == key))
    legacy_match = (job and legacy_digest is not None and model is not None
                    and job.request_fingerprint == legacy_digest and job.model == model)
    if job and job.request_fingerprint != digest and not legacy_match:
        raise ServiceError("Dieser Idempotenzschlüssel wurde bereits mit anderen Eingaben verwendet.", 409, "idempotency_conflict")
    return job


def require_active_owner(db, owner_id):
    owner = db.scalar(select(User).where(User.id == owner_id).with_for_update())
    if not owner or not owner.available:
        raise ServiceError("Der Benutzer ist nicht freigegeben.", 403, "access_denied")
    return owner


class JobService:
    def __init__(self, settings, sessions, owner_id):
        self.settings, self.sessions = settings, sessions
        self.owner_id = uuid.UUID(str(owner_id))

    def query(self):
        return select(Job).join(User, User.id == Job.owner_id).where(
            Job.owner_id == self.owner_id, User.available)

    def get(self, job_id):
        try:
            identity = uuid.UUID(str(job_id))
        except ValueError:
            raise ServiceError("Ungültige Auftrags-ID.") from None
        with self.sessions() as db:
            job = db.scalar(self.query().where(Job.id == identity))
        if not job:
            raise ServiceError("Diese Aufnahme wurde nicht gefunden.", 404, "not_found")
        return job

    def list(self, page=1):
        page = max(1, page)
        with self.sessions() as db:
            total = db.scalar(select(func.count()).select_from(self.query().subquery()))
            jobs = db.scalars(self.query().order_by(Job.created_at.desc()).offset((page - 1) * 20).limit(20)).all()
        queues = queue_status(self.sessions, jobs)
        return dict(jobs=[self.serialize(job, queues=queues) for job in jobs], page=page, total=total, pages=max(1, (total + 19) // 20))

    def serialize(self, job, *, queues=None):
        if queues is None:
            queues = queue_status(self.sessions, [job])
        endpoint = self.settings.base_url + "/api/v1/jobs/" + str(job.id)
        delivery = None
        if job.webhook_url_ciphertext:
            with self.sessions() as db:
                event = db.scalar(select(WebhookDelivery).where(WebhookDelivery.job_id == job.id,
                    WebhookDelivery.job_attempt == job.attempts,
                    Job.status.in_(["completed", "failed", "cancelled"])).join(Job, Job.id == WebhookDelivery.job_id)
                    .order_by(WebhookDelivery.created_at.desc()).limit(1))
            delivery = {"status": event.status if event else "waiting", "attempts": event.attempts if event else 0,
                        "event_id": str(event.id) if event else None}
        return dict(id=str(job.id), filename=job.filename, status=job.status, language=job.language,
            speakers=job.speakers, model=job.model, size_bytes=job.size_bytes, duration_seconds=job.duration_seconds,
            created_at=job.created_at.isoformat(), finished_at=job.finished_at.isoformat() if job.finished_at else None,
            error=job.error, attempt=job.attempts, status_url=endpoint,
            transcript_url=endpoint + "/transcript?format=txt" if job.status == "completed" else None,
            url=self.settings.base_url + "/jobs/" + str(job.id), webhook=delivery, queue=queues.get(job.id))

    def cancel(self, job_id):
        identity = self.get(job_id).id
        with self.sessions.begin() as db:
            job = db.scalar(self.query().where(Job.id == identity).with_for_update(of=Job))
            if not job:
                raise ServiceError("Diese Aufnahme wurde nicht gefunden.", 404, "not_found")
            if job.status in {"cancelling", "cancelled"}:
                return job
            if job.status not in {"queued", "importing", "running"}:
                raise ServiceError("Dieser Auftrag ist bereits beendet.", 409, "not_active")
            job.error = None
            if job.status == "queued":
                job.status, job.finished_at = "cancelled", utcnow()
                job.lease_token = job.remote_url_ciphertext = None
                enqueue_webhook(db, job)
            else:
                job.status = "cancelling"
            return job

    def transcript(self, job_id, kind="txt", offset=None, limit=12000):
        job = self.get(job_id)
        if kind not in {"txt", "html"}:
            raise ServiceError("format muss txt oder html sein.")
        if job.status != "completed":
            raise ServiceError("Das Transkript ist noch nicht verfügbar.", 409, "not_ready")
        field = Transcript.text_content if kind == "txt" else Transcript.html_content
        with self.sessions() as db:
            if offset is None:
                content = db.scalar(select(field).where(Transcript.job_id == job.id))
                if content is None:
                    raise ServiceError("Das Transkript ist nicht vorhanden.", 404, "not_found")
                return content
            if offset < 0 or not 1 <= limit <= 24000:
                raise ServiceError("offset muss positiv und limit zwischen 1 und 24000 sein.")
            record = db.execute(select(func.substr(field, offset + 1, limit), func.length(field))
                                .where(Transcript.job_id == job.id)).first()
        if record is None:
            raise ServiceError("Das Transkript ist nicht vorhanden.", 404, "not_found")
        content, total = record
        return dict(job_id=str(job.id), text=content, offset=offset, total_characters=total,
                    next_offset=offset + len(content) if offset + len(content) < total else None,
                    url=self.settings.base_url + "/jobs/" + str(job.id))

    def upload(self, file, language="auto", speakers="none", idempotency_key=None, fingerprint_extra=None, model=None, grant_epoch=None, **extra):
        if file is None or not file.filename:
            raise ServiceError("Bitte wähle eine Audiodatei aus.")
        filename, extension = options(file.filename, language, speakers)
        model = selected_model(self.settings, model)
        key = request_identity(self.owner_id, idempotency_key, "upload")
        identity = uuid.uuid4()
        directory = job_dir(self.settings, identity)
        directory.mkdir(parents=True)
        original = directory / ("original" + extension)
        try:
            size, sha = 0, hashlib.sha256()
            with original.open("wb") as output:
                while chunk := file.stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > self.settings.max_upload_mb * 1024 * 1024:
                        raise ServiceError("Die Datei ist zu gross.", 413, "upload_too_large")
                    sha.update(chunk)
                    output.write(chunk)
            duration = probe_audio(original)
            inputs = [sha.hexdigest(), filename, language, speakers, fingerprint_extra]
            digest = fingerprint([*inputs, model])
            with self.sessions.begin() as db:
                owner = require_active_owner(db, self.owner_id)
                if grant_epoch is not None and grant_epoch != owner.access_epoch:
                    raise ServiceError("Die Upload-Freigabe ist abgelaufen.", 401, "invalid_upload_grant")
                previous = existing_request(db, key, digest, legacy_digest=fingerprint(inputs), model=model)
                if previous:
                    shutil.rmtree(directory)
                    return previous
                job = Job(id=identity, owner_id=self.owner_id, filename=filename, extension=extension,
                    size_bytes=size, duration_seconds=duration, language=language, speakers=speakers,
                    model=model, audio_sha256=sha.hexdigest(), request_key=key,
                    request_fingerprint=digest if key else None, **extra)
                owner.first_visit = False
                db.add(job)
            return job
        except Exception as exc:
            shutil.rmtree(directory, ignore_errors=True)
            if isinstance(exc, ServiceError):
                raise
            if isinstance(exc, ValueError):
                raise ServiceError(str(exc)) from None
            logger.exception("Upload konnte nicht gespeichert werden")
            raise ServiceError("Die Aufnahme konnte nicht gespeichert werden.", 503, "unavailable") from None
