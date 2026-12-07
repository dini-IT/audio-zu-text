# SPDX-License-Identifier: AGPL-3.0-only
"""Transactional outbox and bounded, signed webhook delivery."""
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import ssl
import time
import uuid
from datetime import timedelta
from urllib.parse import urlsplit

import urllib3
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from .m365_auth import cipher, decrypt
from .models import Job, User, WebhookDelivery, utcnow

RETRY_DELAYS = (30, 120, 600, 1800, 7200)


def validate_url(value, settings):
    if not isinstance(value, str) or not value or len(value) > 4096 or any(ord(c) < 33 for c in value):
        raise ValueError("Eine gültige HTTPS-Webhook-URL angeben.")
    parts = urlsplit(value)
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.fragment
            or parts.hostname.endswith(".") or (parts.port is not None and not 1 <= parts.port <= 65535)):
        raise ValueError("Webhooks benötigen HTTPS ohne Benutzerinfo oder Fragment.")
    try:
        address = ipaddress.ip_address(parts.hostname)
    except ValueError:
        address = None
    if address is not None and not address.is_global and parts.hostname not in settings.webhook_allowed_hosts:
        raise ValueError("Private Webhook-Ziele müssen vom Betreiber freigegeben werden.")
    return parts


def prepare_webhook(url, supplied_secret, settings):
    validate_url(url, settings)
    secret = supplied_secret or secrets.token_urlsafe(32)
    if len(secret) < 32 or len(secret) > 256 or any(ord(c) < 33 or ord(c) > 126 for c in secret):
        raise ValueError("Der Webhook-Schlüssel muss 32–256 druckbare Zeichen ohne Leerzeichen enthalten.")
    encrypt = cipher(settings).encrypt
    return dict(webhook_url_ciphertext=encrypt(url.encode()).decode(),
                webhook_secret_ciphertext=encrypt(secret.encode()).decode(),
                webhook_base_url=settings.base_url), secret


def enqueue_webhook(db, job):
    if not job.webhook_url_ciphertext or job.status not in {"completed", "failed", "cancelled"}:
        return
    identity = uuid.uuid4()
    now = utcnow()
    endpoint = job.webhook_base_url + "/api/v1/jobs/" + str(job.id)
    payload = json.dumps({
        "id": str(identity), "type": "transcription." + job.status, "created_at": now.isoformat(),
        "job": {"id": str(job.id), "status": job.status, "attempt": job.attempts,
                "status_url": endpoint, "transcript_url": endpoint + "/transcript?format=txt" if job.status == "completed" else None},
    }, ensure_ascii=False, separators=(",", ":"))
    db.execute(insert(WebhookDelivery).values(
        id=identity, job_id=job.id, job_attempt=job.attempts, payload=payload,
        url_ciphertext=job.webhook_url_ciphertext, secret_ciphertext=job.webhook_secret_ciphertext,
        status="pending", attempts=0, created_at=now, next_attempt_at=now
    ).on_conflict_do_nothing(constraint="uq_webhook_job_attempt"))


def send_webhook(settings, url, secret, payload, event_id):
    parts = validate_url(url, settings)
    host = parts.hostname.encode("idna").decode("ascii")
    port = parts.port or 443
    records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(record[4][0] for record in records))
    addresses.sort(key=lambda address: ipaddress.ip_address(address).version)
    if not addresses:
        raise ValueError("Webhook-Ziel ist nicht erreichbar.")
    if host not in settings.webhook_allowed_hosts:
        for address in addresses:
            parsed = ipaddress.ip_address(address)
            if not parsed.is_global or (parsed.version == 6 and parsed.ipv4_mapped and not parsed.ipv4_mapped.is_global):
                raise ValueError("Private Webhook-Ziele müssen vom Betreiber freigegeben werden.")
    # Connect to the validated IP, preserving the original hostname for TLS and
    # Host. A second DNS lookup, environment proxy or redirect cannot bypass it.
    context = ssl.create_default_context(cafile=settings.webhook_ca_bundle or None)
    pool = urllib3.HTTPSConnectionPool(addresses[0], port=port, server_hostname=host,
                                      assert_hostname=host, ssl_context=context)
    timestamp = str(int(time.time()))
    body = payload.encode("utf-8")
    signature = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    host_header = ("[" + host + "]") if ":" in host else host
    if port != 443:
        host_header += ":" + str(port)
    try:
        response = pool.request("POST", (parts.path or "/") + ("?" + parts.query if parts.query else ""),
            body=body, headers={"Host": host_header, "Content-Type": "application/json",
                "User-Agent": "Audio-zu-Text/0.4", "X-Audio-Event-Id": event_id,
                "X-Audio-Timestamp": timestamp, "X-Audio-Signature": "sha256=" + signature},
            timeout=urllib3.Timeout(connect=5, read=10), retries=False, redirect=False,
            assert_same_host=False, preload_content=False)
        try:
            return response.status
        finally:
            response.close()
    finally:
        pool.close()


def dispatch_next(settings, sessions):
    # A dedicated notifier keeps network waits out of the transcription worker.
    # The row lock prevents two notifier processes from sending concurrently.
    with sessions.begin() as db:
        event = db.scalar(select(WebhookDelivery).where(WebhookDelivery.status == "pending",
            WebhookDelivery.next_attempt_at <= utcnow()).order_by(WebhookDelivery.next_attempt_at)
            .with_for_update(skip_locked=True).limit(1))
        if not event:
            return False
        job = db.get(Job, event.job_id)
        owner = db.get(User, job.owner_id)
        if not owner or not owner.available:
            event.status = "cancelled"
            return True
        event.attempts += 1
        try:
            status = send_webhook(settings, decrypt(settings, event.url_ciphertext),
                                  decrypt(settings, event.secret_ciphertext), event.payload, str(event.id))
        except Exception:
            # Exceptions may contain destination credentials. Persist only status.
            status = None
        event.last_http_status = status
        if status is not None and 200 <= status < 300:
            event.status, event.delivered_at = "delivered", utcnow()
        elif event.attempts > len(RETRY_DELAYS):
            event.status = "failed"
        else:
            event.next_attempt_at = utcnow() + timedelta(seconds=RETRY_DELAYS[event.attempts - 1])
        return True
