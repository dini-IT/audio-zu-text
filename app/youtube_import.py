# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import json
import sys
import unicodedata

from .import_audio import publish_audio
from .noscribe import TranscriptionError, run_process
from .storage import probe_audio


def import_youtube(settings, sessions, job, original, attempt, heartbeat, stop_event):
    part = attempt / "source.part"
    log = attempt / "youtube.log"
    command = [sys.executable, "-m", "app.youtube_capture", job.source_url, str(attempt),
               str(job.lease_token), job.source, job.language, job.model, str(settings.max_upload_mb * 1024 ** 2)]
    try:
        code = run_process(command, log, heartbeat, stop_event, settings.job_timeout)
        if code:
            message = log.read_text(encoding="utf-8").strip()
            if len(message) > 300 or "\n" in message or not message:
                message = "Der YouTube-Import ist fehlgeschlagen. Bitte prüfe die Quelle und den Worker."
            raise TranscriptionError(message)
        duration = probe_audio(part)
        size = part.stat().st_size
        with part.open("rb") as audio:
            digest = hashlib.file_digest(audio, "sha256").hexdigest()
        title = json.loads((attempt / "youtube.json").read_text()).get("title") or ""
        title = "".join(c for c in title if unicodedata.category(c)[0] != "C" and c not in "/\\").strip()
        heartbeat()
        publish_audio(sessions, job, part, original, digest=digest, duration=duration, size=size,
                      filename=title[:250] + ".wav" if title else None)
    finally:
        part.unlink(missing_ok=True)
