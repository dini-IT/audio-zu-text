# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded, pinned HTTPS imports; never send application credentials to file hosts."""
import hashlib
import ipaddress
import re
import socket
import ssl
import time
import uuid
from urllib.parse import unquote, urlsplit

import urllib3
from sqlalchemy import func, select, update

from .m365_auth import cipher, decrypt
from .models import Job, User, utcnow
from .services import ServiceError, existing_request, fingerprint, options, request_identity, require_active_owner, selected_model
from .storage import job_dir, probe_audio
from .queue import finish_cancellation


def validate_file_url(value, settings):
    try:
        parts = urlsplit(value)
        if (not value or len(value) > 8192 or any(ord(c) < 33 or ord(c) > 126 for c in value)
                or "\\" in value or parts.scheme != "https" or not parts.hostname
                or parts.username or parts.password or parts.fragment
                or (parts.port is not None and not 1 <= parts.port <= 65535)):
            raise ValueError()
    except (ValueError, TypeError):
        raise ServiceError("Die Dateireferenz enthält keine gültige HTTPS-Download-Adresse. "
                           "Der Client muss die ausgewählte Datei hochladen und als Dateireferenz übergeben.",
                           400, "invalid_file_reference") from None
    # File uploads use regional OpenAI hosts. This one explicit opt-in covers
    # direct subdomains only; arbitrary wildcard domains remain unsupported.
    regional_openai_host = (
        "*.oaiusercontent.com" in settings.mcp_file_hosts
        and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.oaiusercontent\.com", parts.hostname)
    )
    if parts.hostname not in settings.mcp_file_hosts and not regional_openai_host:
        # Report only a syntactically valid hostname, never a signed URL, path,
        # query string, credentials, or arbitrary user-controlled text.
        host = parts.hostname
        if len(host) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                                      for label in host.split(".")):
            host = "(ungültiger Hostname)"
        raise ServiceError(f"Der Datei-Host {host} ist für MCP-Uploads nicht freigegeben. "
                           "Der Betreiber muss den Host prüfen und in MCP_FILE_HOSTS für MCP und Importer freigeben. "
                           "Danach die Datei erneut übergeben.", 400, "file_host_not_allowed")
    return parts


def create_import(settings, sessions, owner_id, file, language, speakers, idempotency_key, model=None):
    parts = validate_file_url(file["download_url"], settings)
    name = file.get("file_name") or unquote(parts.path.rsplit("/", 1)[-1])
    filename, extension = options(name, language, speakers)
    model = selected_model(settings, model)
    key = request_identity(owner_id, idempotency_key, "mcp-import")
    inputs = [file, language, speakers]
    digest = fingerprint([*inputs, model])
    with sessions.begin() as db:
        owner = require_active_owner(db, owner_id)
        previous = existing_request(db, key, digest, legacy_digest=fingerprint(inputs), model=model)
        if previous:
            return previous
        pending = db.scalar(select(func.count()).select_from(Job).where(Job.owner_id == owner_id,
            Job.remote_url_ciphertext.is_not(None), Job.status.in_(["queued", "importing"])))
        if pending >= 3:
            raise ServiceError("Es laufen bereits drei Dateiimporte. Bitte zuerst deren Abschluss abwarten.", 429, "import_limit")
        job = Job(owner_id=owner_id, filename=filename, extension=extension, size_bytes=0,
            duration_seconds=0, language=language, speakers=speakers, model=model,
            source="mcp", status="queued", request_key=key, request_fingerprint=digest,
            remote_url_ciphertext=cipher(settings).encrypt(file["download_url"].encode()).decode())
        owner.first_visit = False
        db.add(job)
    return job


def download_file(settings, url, destination, heartbeat):
    parts = validate_file_url(url, settings)
    try:
        results = socket.getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
        results.sort(key=lambda row: row[0] != socket.AF_INET)
        addresses = list(dict.fromkeys(row[4][0] for row in results))
    except OSError:
        raise ServiceError("Der Datei-Host ist nicht erreichbar.", 502, "download_failed") from None
    if not addresses:
        raise ServiceError("Der Datei-Host ist nicht erreichbar.", 502, "download_failed")
    if parts.hostname not in settings.mcp_file_private_hosts:
        for address in addresses:
            ip = ipaddress.ip_address(address)
            if not ip.is_global or (ip.version == 6 and ip.ipv4_mapped and not ip.ipv4_mapped.is_global):
                raise ServiceError("Private Datei-Zieladressen sind nicht freigegeben.", 400, "unsafe_destination")
    context = ssl.create_default_context(cafile=settings.mcp_file_ca_bundle or None)
    pool = urllib3.HTTPSConnectionPool(addresses[0], port=parts.port or 443,
        server_hostname=parts.hostname, assert_hostname=parts.hostname, ssl_context=context)
    started, size, sha = time.monotonic(), 0, hashlib.sha256()
    try:
        response = pool.request("GET", (parts.path or "/") + ("?" + parts.query if parts.query else ""),
            headers={"Host": parts.netloc, "Accept-Encoding": "identity"},
            timeout=urllib3.Timeout(connect=5, read=10), retries=False, redirect=False,
            assert_same_host=False, preload_content=False)
        try:
            if response.status != 200:
                raise ServiceError("Der Download ist fehlgeschlagen oder der Link ist abgelaufen. Bitte eine frische Dateireferenz übergeben.", 502, "download_failed")
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ServiceError("Komprimierte HTTP-Antworten werden nicht angenommen.")
            maximum = settings.max_upload_mb * 1024 * 1024
            length = response.headers.get("Content-Length")
            if length and (not length.isdigit() or int(length) > maximum):
                raise ServiceError("Die Datei ist zu gross.", 413, "upload_too_large")
            with destination.open("wb") as output:
                # read1 returns after one socket read, so a slow trickle cannot
                # postpone the total deadline until a full chunk has accumulated.
                while chunk := response.read1(256 * 1024, decode_content=False):
                    heartbeat()
                    if time.monotonic() - started > 180:
                        raise ServiceError("Der Datei-Download hat zu lange gedauert.", 504, "download_timeout")
                    size += len(chunk)
                    if size > maximum:
                        raise ServiceError("Die Datei ist zu gross.", 413, "upload_too_large")
                    output.write(chunk)
                    sha.update(chunk)
            if not size:
                raise ServiceError("Die Datei ist leer.")
            return size, sha.hexdigest()
        finally:
            response.close()
    except (urllib3.exceptions.HTTPError, OSError):
        raise ServiceError("Der Datei-Download oder die TLS-Prüfung ist fehlgeschlagen.", 502, "download_failed") from None
    finally:
        pool.close()


def claim_import(sessions):
    with sessions.begin() as db:
        job = db.scalar(select(Job).where(Job.status == "queued", Job.remote_url_ciphertext.is_not(None))
                        .order_by(Job.created_at).with_for_update(skip_locked=True).limit(1))
        if not job:
            return None
        job.status, job.lease_token = "importing", uuid.uuid4()
        job.started_at = job.heartbeat_at = utcnow()
        return job


def process_import(settings, sessions, job, tick=lambda: None):
    directory = job_dir(settings, job.id)
    directory.mkdir(parents=True, exist_ok=True)
    partial = directory / ("import-" + str(job.lease_token) + ".part")

    def heartbeat():
        tick()
        with sessions.begin() as db:
            active = db.scalar(select(User.available).where(User.id == job.owner_id))
            if not active:
                raise ServiceError("Der Benutzer ist nicht freigegeben.", 403, "access_denied")
            updated = db.execute(update(Job).where(Job.id == job.id, Job.status == "importing",
                Job.lease_token == job.lease_token).values(heartbeat_at=utcnow())).rowcount
            if not updated:
                raise ServiceError("Die Dateiübernahme wurde bereits beendet.", 409, "lease_lost")
    try:
        heartbeat()
        size, sha = download_file(settings, decrypt(settings, job.remote_url_ciphertext), partial, heartbeat)
        duration = probe_audio(partial)
        heartbeat()
        with sessions.begin() as db:
            require_active_owner(db, job.owner_id)
            current = db.scalar(select(Job).where(Job.id == job.id).with_for_update())
            if current.status != "importing" or current.lease_token != job.lease_token:
                return
            partial.replace(directory / ("original" + job.extension))
            current.size_bytes, current.duration_seconds, current.audio_sha256 = size, duration, sha
            current.imported_at = utcnow()
            current.status, current.remote_url_ciphertext = "queued", None
            current.lease_token = current.heartbeat_at = current.started_at = None
    except Exception as exc:
        message = str(exc) if isinstance(exc, (ServiceError, ValueError)) else "Die Dateiübernahme ist fehlgeschlagen. Bitte eine frische Dateireferenz übergeben."
        with sessions.begin() as db:
            db.execute(update(Job).where(Job.id == job.id, Job.status == "importing",
                Job.lease_token == job.lease_token).values(status="failed", error=message,
                finished_at=utcnow(), lease_token=None, remote_url_ciphertext=None))
    finally:
        partial.unlink(missing_ok=True)
        finish_cancellation(sessions, job.id, job.lease_token)
