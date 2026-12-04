# SPDX-License-Identifier: AGPL-3.0-only
import asyncio
import socket
import ssl
import threading
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx2
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client

from app.file_imports import claim_import, create_import, download_file, process_import, validate_file_url
from app.models import Job, User, utcnow
from app.queue import claim_job, recover_stale_jobs
from app.services import JobService, ServiceError
from app.worker import process_job
from test_mcp import credential, http_server, reference


@pytest.fixture
def file_host(app, tmp_path, audio_bytes):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1)).add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]), False)
        .sign(key, hashes.SHA256()))
    cert_path, key_path = tmp_path / 'cert.pem', tmp_path / 'key.pem'
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    received = []
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append((self.path, dict(self.headers)))
            self.send_response(302 if self.path == '/redirect' else 200)
            self.send_header('Location', '/followed')
            if self.path == '/encoded':
                self.send_header('Content-Encoding', 'gzip')
            if self.path == '/huge-header':
                self.send_header('Content-Length', str(2 * 1024 * 1024))
            self.end_headers()
            body = b'fake' if self.path == '/fake' else (b'x' * (1024 * 1024 + 1) if self.path == '/huge-stream' else audio_bytes)
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
                pass
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    settings = replace(app.extensions['settings'], mcp_file_hosts=('localhost',),
                       mcp_file_private_hosts=('localhost',), mcp_file_ca_bundle=str(cert_path))
    try:
        yield settings, f'https://localhost:{server.server_port}', received
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_mcp_real_http_and_https_import_then_worker_and_database_transcript(app, file_host, monkeypatch, audio_bytes):
    settings, url, received = file_host
    sessions = app.extensions['sessions']
    raw, _ = credential(app)
    def cli(command, log_path, *args):
        Path(command[5]).write_text('<html><body>Hallo aus MCP.</body></html>')
        Path(log_path).write_text('Transcription completed successfully!')
        return 0
    monkeypatch.setattr('app.worker.run_process', cli)
    with http_server(app, settings) as running:
        async def flow():
            async with httpx2.AsyncClient(headers={'Authorization': 'Bearer ' + raw}) as http:
                async with Client(streamable_http_client(running.base_url + '/mcp', http_client=http)) as client:
                    args = {'file': {**reference(), 'download_url': url + '/memo.wav?temporary=secret'}, 'idempotency_key': 'https-import'}
                    first = await client.call_tool('transcribe_audio', args)
                    assert not first.is_error
                    job_id = first.structured_content['job']['id']
                    repeat = await client.call_tool('transcribe_audio', args)
                    assert repeat.structured_content['job']['id'] == job_id
                    assert claim_job(sessions) is None  # noScribe must wait for the download.
                    job = claim_import(sessions)
                    assert job and claim_import(sessions) is None
                    process_import(settings, sessions, job)
                    with sessions() as db:
                        imported = db.get(Job, job.id)
                        assert imported.imported_at and imported.remote_url_ciphertext is None
                        assert imported.size_bytes == len(audio_bytes) and imported.duration_seconds == 1
                    queued = claim_job(sessions)
                    assert queued.id == job.id
                    process_job(settings, sessions, queued, lambda: None, threading.Event())
                    status = await client.call_tool('get_transcription_status', {'job_id': job_id})
                    assert status.structured_content['job']['status'] == 'completed'
                    transcript = await client.call_tool('get_transcript', {'job_id': job_id})
                    assert 'Hallo aus MCP.' in transcript.structured_content['text']
        asyncio.run(flow())
    assert len(received) == 1
    assert received[0][0] == '/memo.wav?temporary=secret'
    assert not {'authorization', 'cookie'}.intersection(k.lower() for k in received[0][1])


@pytest.mark.parametrize('path', ['/redirect', '/encoded', '/huge-header', '/huge-stream', '/fake'])
def test_import_failure_clears_url_and_partial_file(app, file_host, path):
    settings, url, received = file_host
    sessions = app.extensions['sessions']
    job = create_import(settings, sessions, app.config['TEST_USER'].id,
                        {**reference(), 'download_url': url + path}, 'auto', 'none', 'bad-file')
    process_import(settings, sessions, claim_import(sessions))
    with sessions() as db:
        failed = db.get(Job, job.id)
        assert failed.status == 'failed' and failed.remote_url_ciphertext is None
        assert failed.error and 'https://' not in failed.error
    assert not list(settings.data_dir.glob('recordings/*/*'))
    assert [path for path, _ in received] == [path]
    assert claim_job(sessions) is None


def test_download_requires_valid_tls_and_explicit_private_address_opt_in(app, file_host, tmp_path):
    settings, url, received = file_host
    with pytest.raises(ServiceError, match='TLS'):
        download_file(replace(settings, mcp_file_ca_bundle=''), url, tmp_path / 'download', lambda: None)
    with pytest.raises(ServiceError, match='Private'):
        download_file(replace(settings, mcp_file_private_hosts=()), url, tmp_path / 'download', lambda: None)
    assert not received


@pytest.mark.parametrize('url', ['http://files.oaiusercontent.com/file.wav', 'https://127.0.0.1/file.wav',
    'https://files.oaiusercontent.com.attacker.example/file.wav', 'https://user:secret@files.oaiusercontent.com/file.wav',
    'file:///etc/passwd', 'https://files.oaiusercontent.com/file.wav#fragment', 'https://files.oaiusercontent.com/\nfile.wav'])
def test_only_exact_allowed_https_hosts(app, url):
    with pytest.raises(ServiceError):
        validate_file_url(url, app.extensions['settings'])


def test_upload_host_error_identifies_configuration_without_leaking_file_url(app):
    url = 'https://uploads.example.test/private-recording.m4a?signature=secret-token'
    with pytest.raises(ServiceError) as error:
        validate_file_url(url, app.extensions['settings'])
    assert error.value.code == 'file_host_not_allowed'
    assert 'uploads.example.test' in str(error.value)
    assert 'MCP_FILE_HOSTS' in str(error.value)
    assert 'private-recording' not in str(error.value)
    assert 'secret-token' not in str(error.value)
    configured = replace(app.extensions['settings'], mcp_file_hosts=('uploads.example.test',))
    assert validate_file_url(url, configured).hostname == 'uploads.example.test'


@pytest.mark.parametrize('host', ['files.oaiusercontent.com',
    'sdmntprdenmarkeast.oaiusercontent.com', 'sdmntprindiasocentral.oaiusercontent.com'])
def test_regional_openai_hosts_require_explicit_opt_in(app, host):
    settings = replace(app.extensions['settings'], mcp_file_hosts=('*.oaiusercontent.com',))
    assert validate_file_url('https://' + host + '/audio.m4a', settings).hostname == host


@pytest.mark.parametrize('host', ['oaiusercontent.com', 'eviloaiusercontent.com',
    'files.oaiusercontent.com.attacker.example', 'nested.files.oaiusercontent.com',
    '127.0.0.1', '-invalid.oaiusercontent.com', 'evil.example.com'])
def test_openai_opt_in_does_not_allow_other_hosts(app, host):
    settings = replace(app.extensions['settings'], mcp_file_hosts=('*.oaiusercontent.com', '*.example.com'))
    with pytest.raises(ServiceError):
        validate_file_url('https://' + host + '/audio.m4a', settings)


@pytest.mark.parametrize('url', ['/Users/person/recording.m4a', 'file:///private/recording.m4a',
    'https://user:secret@uploads.example.test/private.m4a?token=secret'])
def test_invalid_upload_reference_is_distinct_from_unapproved_host(app, url):
    with pytest.raises(ServiceError) as error:
        validate_file_url(url, app.extensions['settings'])
    assert error.value.code == 'invalid_file_reference'
    assert 'secret' not in str(error.value)
    assert 'recording' not in str(error.value)


@pytest.mark.parametrize('hosts', [('files.oaiusercontent.com',), ('*.oaiusercontent.com',)])
def test_any_private_dns_answer_is_rejected_before_connect(app, monkeypatch, tmp_path, hosts):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('8.8.8.8', 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))])
    monkeypatch.setattr('app.file_imports.urllib3.HTTPSConnectionPool', lambda *args, **kwargs: pytest.fail('must not connect'))
    with pytest.raises(ServiceError, match='Private'):
        download_file(replace(app.extensions['settings'], mcp_file_hosts=hosts),
                      reference()['download_url'], tmp_path / 'download', lambda: None)


def test_stale_import_erases_reference_and_requires_fresh_upload(app):
    settings, sessions = app.extensions['settings'], app.extensions['sessions']
    create_import(settings, sessions, app.config['TEST_USER'].id, reference(), 'auto', 'none', 'stale')
    job = claim_import(sessions)
    with sessions.begin() as db:
        db.get(Job, job.id).heartbeat_at = utcnow() - timedelta(minutes=10)
    assert recover_stale_jobs(sessions, 180) == 1
    failed = JobService(settings, sessions, app.config['TEST_USER'].id).get(job.id)
    assert failed.status == 'failed' and failed.remote_url_ciphertext is None
    assert 'frische Dateireferenz' in failed.error


def test_blocked_owner_prevents_any_download(app, monkeypatch):
    settings, sessions = app.extensions['settings'], app.extensions['sessions']
    job = create_import(settings, sessions, app.config['TEST_USER'].id, reference(), 'auto', 'none', 'suspended')
    with sessions.begin() as db:
        db.get(User, app.config['TEST_USER'].id).active = False
    monkeypatch.setattr('app.file_imports.download_file', lambda *args: pytest.fail('must not download'))
    process_import(settings, sessions, claim_import(sessions))
    with sessions() as db:
        assert db.get(Job, job.id).status == 'failed'
