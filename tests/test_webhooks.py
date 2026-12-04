# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import hmac
import io
import json
import socket
import ssl
import threading
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from urllib3.exceptions import SSLError
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from sqlalchemy import func, select

from app.api_tokens import issue_token
from app.models import Job, User, WebhookDelivery, utcnow
from app.queue import claim_job, recover_stale_jobs
from app.webhooks import dispatch_next, enqueue_webhook, send_webhook
from app.worker import process_job


def upload_hook(app, audio_bytes):
    raw, _ = issue_token(app.extensions['settings'], app.extensions['sessions'], app.config['TEST_USER'], 'Webhook test')
    response = app.test_client().post('/api/v1/jobs', headers={'Authorization': 'Bearer ' + raw}, data={
        'audio': (io.BytesIO(audio_bytes), 'hook.wav'), 'webhook_url': 'https://receiver.example/hook?secret=hidden'})
    assert response.status_code == 202
    return response.json


def finish(app, monkeypatch, success=True):
    job = claim_job(app.extensions['sessions'])
    def fake_cli(command, log_path, *args):
        Path(command[5]).write_text('<html><body>Hallo API.</body></html>')
        Path(log_path).write_text('Transcription completed successfully!' if success else 'error')
        return 0 if success else 1
    monkeypatch.setattr('app.worker.run_process', fake_cli)
    process_job(app.extensions['settings'], app.extensions['sessions'], job, lambda: None, threading.Event())
    return job


@pytest.mark.parametrize('success', [True, False])
def test_worker_emits_one_durable_event_only_after_terminal_status(app, audio_bytes, monkeypatch, success):
    result = upload_hook(app, audio_bytes)
    job = finish(app, monkeypatch, success)
    with app.extensions['sessions'].begin() as db:
        record = db.get(Job, job.id)
        enqueue_webhook(db, record)
        events = db.scalars(select(WebhookDelivery)).all()
        assert len(events) == 1
        event = events[0]
        payload = json.loads(event.payload)
        assert payload['type'] == ('transcription.completed' if success else 'transcription.failed')
        assert payload['job']['id'] == result['job']['id']
        assert payload['job']['attempt'] == 1
        assert 'hidden' not in event.url_ciphertext
        assert result['webhook_signing_secret'] not in event.secret_ciphertext
        assert 'Hallo API.' not in event.payload


def test_stale_worker_emits_failure_notification(app, audio_bytes):
    upload_hook(app, audio_bytes)
    job = claim_job(app.extensions['sessions'])
    with app.extensions['sessions'].begin() as db:
        db.get(Job, job.id).heartbeat_at = utcnow() - timedelta(minutes=10)
    assert recover_stale_jobs(app.extensions['sessions'], 180) == 1
    with app.extensions['sessions']() as db:
        event = db.scalar(select(WebhookDelivery))
        assert json.loads(event.payload)['type'] == 'transcription.failed'


def test_retry_keeps_event_id_payload_and_final_delivery_status(app, audio_bytes, monkeypatch):
    result = upload_hook(app, audio_bytes)
    finish(app, monkeypatch)
    deliveries = []
    def send(settings, url, secret, payload, identity):
        assert url == 'https://receiver.example/hook?secret=hidden'
        assert secret == result['webhook_signing_secret']
        deliveries.append((identity, payload))
        return 503 if len(deliveries) == 1 else 204
    monkeypatch.setattr('app.webhooks.send_webhook', send)
    assert dispatch_next(app.extensions['settings'], app.extensions['sessions'])
    assert not dispatch_next(app.extensions['settings'], app.extensions['sessions'])
    with app.extensions['sessions'].begin() as db:
        event = db.scalar(select(WebhookDelivery))
        assert event.status == 'pending' and event.attempts == 1
        event.next_attempt_at = utcnow() - timedelta(seconds=1)
    assert dispatch_next(app.extensions['settings'], app.extensions['sessions'])
    assert deliveries[0] == deliveries[1]
    with app.extensions['sessions']() as db:
        event = db.scalar(select(WebhookDelivery))
        assert event.status == 'delivered' and event.attempts == 2 and event.delivered_at


def test_failed_notifications_stop_after_six_attempts_without_secret_leak(app, audio_bytes, monkeypatch):
    upload_hook(app, audio_bytes)
    finish(app, monkeypatch)
    def fail(*args):
        raise RuntimeError('secret-in-destination')
    monkeypatch.setattr('app.webhooks.send_webhook', fail)
    for attempt in range(6):
        with app.extensions['sessions'].begin() as db:
            db.scalar(select(WebhookDelivery)).next_attempt_at = utcnow() - timedelta(seconds=1)
        assert dispatch_next(app.extensions['settings'], app.extensions['sessions'])
    with app.extensions['sessions']() as db:
        event = db.scalar(select(WebhookDelivery))
        assert event.status == 'failed' and event.attempts == 6 and event.last_http_status is None
    assert not dispatch_next(app.extensions['settings'], app.extensions['sessions'])


def test_suspended_owner_cancels_notification(app, audio_bytes, monkeypatch):
    upload_hook(app, audio_bytes)
    finish(app, monkeypatch)
    with app.extensions['sessions'].begin() as db:
        db.get(User, app.config['TEST_USER'].id).active = False
    monkeypatch.setattr('app.webhooks.send_webhook', lambda *_: pytest.fail('must not send'))
    assert dispatch_next(app.extensions['settings'], app.extensions['sessions'])
    with app.extensions['sessions']() as db:
        assert db.scalar(select(WebhookDelivery)).status == 'cancelled'


def test_parallel_notifiers_skip_delivery_already_in_progress(app, audio_bytes, monkeypatch):
    upload_hook(app, audio_bytes)
    finish(app, monkeypatch)
    started, release = threading.Event(), threading.Event()
    calls = []
    def send(*args):
        calls.append(args[-1])
        started.set()
        assert release.wait(5)
        return 204
    monkeypatch.setattr('app.webhooks.send_webhook', send)
    errors = []
    def dispatch():
        try:
            dispatch_next(app.extensions['settings'], app.extensions['sessions'])
        except Exception as exc:
            errors.append(exc)
    thread = threading.Thread(target=dispatch)
    thread.start()
    try:
        assert started.wait(5)
        assert not dispatch_next(app.extensions['settings'], app.extensions['sessions'])
    finally:
        release.set()
        thread.join(timeout=5)
    assert not errors and len(calls) == 1


def test_outbox_rolls_back_with_job_completion(app, audio_bytes):
    upload_hook(app, audio_bytes)
    job = claim_job(app.extensions['sessions'])
    with pytest.raises(RuntimeError):
        with app.extensions['sessions'].begin() as db:
            record = db.get(Job, job.id)
            record.status = 'completed'
            enqueue_webhook(db, record)
            raise RuntimeError('simulate failed transaction')
    with app.extensions['sessions']() as db:
        assert db.get(Job, job.id).status == 'running'
        assert db.scalar(select(func.count()).select_from(WebhookDelivery)) == 0


def test_private_dns_answer_is_rejected_before_connect(app, monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))])
    monkeypatch.setattr('app.webhooks.urllib3.HTTPSConnectionPool', lambda *args, **kw: pytest.fail('must not connect'))
    with pytest.raises(ValueError, match='Private'):
        send_webhook(app.extensions['settings'], 'https://public.example/hook', 'x' * 32, '{}', str(uuid.uuid4()))


def test_real_https_webhook_hmac_ca_verification_and_no_redirect(app, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1)).add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]), False)
        .sign(key, hashes.SHA256()))
    cert_path, key_path = tmp_path / 'cert.pem', tmp_path / 'key.pem'
    cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    received = []
    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append((self.path, dict(self.headers), self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(302 if self.path == '/redirect' else 204)
            self.send_header('Location', '/should-not-follow')
            self.end_headers()
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Receiver)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    settings = replace(app.extensions['settings'], webhook_allowed_hosts=('localhost',), webhook_ca_bundle=str(cert_path))
    url = f'https://localhost:{server.server_port}'
    identity, secret, payload = str(uuid.uuid4()), 'x' * 32, '{"status":"completed"}'
    try:
        assert send_webhook(settings, url + '/done?q=1', secret, payload, identity) == 204
        path, headers, body = received[0]
        assert path == '/done?q=1' and body == payload.encode()
        assert headers['X-Audio-Event-Id'] == identity
        expected = hmac.new(secret.encode(), headers['X-Audio-Timestamp'].encode() + b'.' + body, hashlib.sha256).hexdigest()
        assert hmac.compare_digest(headers['X-Audio-Signature'], 'sha256=' + expected)
        assert 'Authorization' not in headers
        assert send_webhook(settings, url + '/redirect', secret, payload, identity) == 302
        assert len(received) == 2
        with pytest.raises(SSLError):
            send_webhook(replace(settings, webhook_ca_bundle=''), url + '/done', secret, payload, identity)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
