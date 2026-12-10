# SPDX-License-Identifier: AGPL-3.0-only
"""Store only a canonical, single-video YouTube URL with the owner's job."""
import re
from urllib.parse import parse_qs, urlsplit

from .models import Job
from .services import ServiceError, existing_request, fingerprint, options, request_identity, require_active_owner, selected_model

SOURCES = {"after_stream": "youtube", "live_preview": "youtube_live"}
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


def video_id(value):
    invalid = ServiceError("Bitte einen YouTube-Link zu einem einzelnen Video oder Livestream eingeben.")
    if not isinstance(value, str) or len(value) > 2048:
        raise invalid
    try:
        url = urlsplit(value.strip())
    except ValueError:
        raise invalid from None
    if url.scheme != "https":
        raise invalid
    if url.netloc.lower() == "youtu.be":
        candidate = url.path.removeprefix("/")
    elif url.netloc.lower() in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if url.path == "/watch":
            values = parse_qs(url.query, keep_blank_values=True).get("v", [])
            candidate = values[0] if len(values) == 1 else ""
        else:
            match = re.fullmatch(r"/(?:live|shorts)/([^/]+)", url.path)
            candidate = match[1] if match else ""
    else:
        raise invalid
    if not VIDEO_ID.fullmatch(candidate):
        raise invalid
    return candidate


def create_youtube_job(service, url, mode="after_stream", language="auto", speakers="none",
                       model=None, idempotency_key=None):
    identity = video_id(url)
    if mode not in SOURCES:
        raise ServiceError("Bitte einen gültigen Livestream-Modus wählen.")
    filename, extension = options(f"YouTube-{identity}.wav", language, speakers)
    model = selected_model(service.settings, model)
    key = request_identity(service.owner_id, idempotency_key, "youtube")
    digest = fingerprint([identity, mode, language, speakers, model])
    with service.sessions.begin() as db:
        owner = require_active_owner(db, service.owner_id)
        previous = existing_request(db, key, digest)
        if previous:
            return previous
        job = Job(owner_id=service.owner_id, filename=filename, extension=extension,
                  source=SOURCES[mode], source_url=f"https://www.youtube.com/watch?v={identity}",
                  language=language, speakers=speakers, model=model, size_bytes=0, duration_seconds=0,
                  request_key=key, request_fingerprint=digest if key else None)
        owner.first_visit = False
        db.add(job)
    return job
