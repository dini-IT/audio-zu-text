# SPDX-License-Identifier: AGPL-3.0-only
import os
import time

from sqlalchemy import select

from .graph import GraphClient, audio_metadata
from .m365_auth import M365Error, access_token
from .models import Job, utcnow
from .noscribe import TranscriptionError
from .storage import probe_audio


def import_audio(settings, sessions, job, original, attempt, heartbeat, stop_event):
    if not job.connection_id or job.imported_at:
        return
    deadline = time.monotonic() + settings.job_timeout

    def tick():
        heartbeat()
        if time.monotonic() > deadline:
            raise M365Error('Der Download hat das Zeitlimit überschritten. Bitte starte den Auftrag erneut.')

    part = attempt / 'source.part'
    limit = settings.max_upload_mb * 1024 * 1024
    try:
        tick()
        with GraphClient(access_token(settings, sessions, job.connection_id)) as graph:
            before = graph.item(job.drive_id, job.item_id)
            _, extension, size = audio_metadata(before, limit)
            if before['eTag'] != job.source_version or extension != job.extension:
                raise M365Error('Die Quelldatei wurde geändert. Bitte wähle die aktuelle Version in Microsoft 365 erneut aus.')
            digest = graph.download(job.drive_id, job.item_id, part, limit, size, tick, stop_event)
            if graph.item(job.drive_id, job.item_id).get('eTag') != job.source_version:
                raise M365Error('Die Datei wurde während des Downloads geändert. Bitte wähle sie erneut aus.')
        tick()
        try:
            duration = probe_audio(part)
        except ValueError as exc:
            raise M365Error(str(exc)) from None
        publish_audio(sessions, job, part, original, digest=digest, duration=duration, size=size)
    finally:
        part.unlink(missing_ok=True)


def publish_audio(sessions, job, part, original, *, digest, duration, size, filename=None):
    with sessions.begin() as db:
        current = db.scalar(select(Job).where(Job.id == job.id).with_for_update())
        if current is None or current.status != "importing" or current.lease_token != job.lease_token:
            raise TranscriptionError("Der Importauftrag ist nicht mehr aktiv.")
        os.replace(part, original)
        if filename:
            current.filename = filename
        current.audio_sha256, current.imported_at = digest, utcnow()
        current.duration_seconds, current.size_bytes = duration, size
        current.status = "running"
