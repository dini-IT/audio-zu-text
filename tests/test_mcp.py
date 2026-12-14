# SPDX-License-Identifier: AGPL-3.0-only
import asyncio
import io
import logging
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import httpx2
import jwt
import pytest
import requests
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import func, select

from app.api_tokens import issue_token
from app.file_imports import create_import
from app.mcp_auth import READ, WRITE, TokenVerifier
from app.mcp_server import create_mcp
from app.models import SCHEMA_REVISION, EntraIdentity, ApiToken, Job, Transcript, User, utcnow
from app.services import JobService, ServiceError
from conftest import CLIENT, OBJECT, TENANT


@contextmanager
def http_server(app, settings=None, verifier=None):
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    settings = replace(settings or app.extensions['settings'], base_url=f'http://localhost:{port}')
    application, _ = create_mcp(settings, app.extensions['sessions'], verifier)
    server = uvicorn.Server(uvicorn.Config(application, log_level='error', access_log=False))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and time.monotonic() < deadline:
            time.sleep(.01)
        assert server.started
        yield settings
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        sock.close()
        assert not thread.is_alive()


def credential(app, user=None):
    return issue_token(app.extensions['settings'], app.extensions['sessions'],
                       user or app.config['TEST_USER'], 'MCP test')


def rpc(settings, raw, method, params=None, **headers):
    return requests.post(settings.base_url + '/mcp', timeout=5,
        headers={'Authorization': 'Bearer ' + raw, 'Accept': 'application/json, text/event-stream',
                 'MCP-Protocol-Version': '2025-11-25', **headers},
        json={'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})


def reference():
    return dict(download_url='https://files.oaiusercontent.com/audio.wav?secret=test',
                file_id='file-test', file_name='memo.wav', mime_type='audio/wav')


def test_health_requires_current_schema(app):
    from sqlalchemy import text
    sessions = app.extensions['sessions']
    with http_server(app) as settings:
        response = requests.get(settings.base_url + '/healthz', timeout=5)
        assert response.status_code == 200 and response.json() == {'status': 'ok'}
        try:
            with sessions.begin() as db:
                db.execute(text("UPDATE alembic_version SET version_num='005'"))
            assert requests.get(settings.base_url + '/healthz', timeout=5).status_code == 503
        finally:
            with sessions.begin() as db:
                db.execute(text("UPDATE alembic_version SET version_num=:revision"), {"revision": SCHEMA_REVISION})


def test_real_http_sdk_tools_schema_owner_and_transcript(app):
    raw, _ = credential(app)
    sessions = app.extensions['sessions']
    with sessions.begin() as db:
        job = Job(owner_id=app.config['TEST_USER'].id, filename='memo.wav', extension='.wav',
                  size_bytes=32000, duration_seconds=1, language='de', speakers='none', model='small', status='completed')
        db.add(job)
        db.flush()
        db.add(Transcript(job_id=job.id, text_content='Ä🙂漢字' * 7000, html_content='<p>Text</p>'))
    with http_server(app) as settings:
        async def exercise():
            async with httpx2.AsyncClient(headers={'Authorization': 'Bearer ' + raw}) as http:
                async with Client(streamable_http_client(settings.base_url + '/mcp', http_client=http)) as client:
                    tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                    assert set(tools) == {'get_current_user', 'transcribe_audio', 'transcribe_youtube', 'prepare_audio_upload', 'get_transcription_status', 'list_transcriptions', 'get_transcript', 'cancel_transcription'}
                    start = tools['transcribe_audio']
                    assert start.meta['openai/fileParams'] == ['file']
                    assert start.annotations.idempotent_hint and not start.annotations.read_only_hint
                    schema = start.input_schema
                    file = schema['$defs']['FileInput']
                    assert set(file['properties']) == {'download_url', 'file_id', 'file_name', 'mime_type'}
                    assert file['required'] == ['download_url', 'file_id']
                    profile = await client.call_tool('get_current_user', {})
                    assert profile.structured_content['id'] == str(app.config['TEST_USER'].id)
                    assert (await client.call_tool('list_transcriptions', {})).structured_content['total'] == 1
                    content, offset = '', 0
                    while offset is not None:
                        result = await client.call_tool('get_transcript', {'job_id': str(job.id), 'offset': offset})
                        assert not result.is_error
                        data = result.structured_content
                        content += data['text']
                        offset = data['next_offset']
                    assert content == 'Ä🙂漢字' * 7000
                    arguments = {'url': 'https://youtu.be/AbCdEf_1234', 'mode': 'live_preview',
                                 'model': 'small', 'idempotency_key': 'youtube-test'}
                    created = await client.call_tool('transcribe_youtube', arguments)
                    assert not created.is_error
                    queued = created.structured_content['job']
                    assert queued['status'] == 'queued' and queued['model'] == 'small'
                    again = await client.call_tool('transcribe_youtube', arguments)
                    assert again.structured_content['job']['id'] == queued['id']
                    missing = await client.call_tool('get_transcription_status', {'job_id': str(uuid.uuid4())})
                    assert missing.is_error and 'not_found' in missing.content[0].text
        asyncio.run(exercise())
        # Independent JSON-RPC client, including auth discovery and scope metadata.
        response = rpc(settings, '', 'tools/list')
        assert response.status_code == 401
        assert 'resource_metadata=' in response.headers['WWW-Authenticate']
        metadata = requests.get(settings.base_url + '/.well-known/oauth-protected-resource/mcp', timeout=5).json()
        assert metadata['resource'] == settings.base_url + '/mcp'
        assert metadata['authorization_servers'] == [f'https://login.microsoftonline.com/{TENANT}/v2.0']
        assert rpc(settings, raw, 'tools/call', {'name': 'get_current_user', 'arguments': {}}).json()['result']['structuredContent']['id'] == str(app.config['TEST_USER'].id)
        assert rpc(settings, raw, 'tools/list', Origin='https://attacker.example').status_code == 403
        assert rpc(settings, raw, 'tools/list', Host='attacker.example').status_code == 400


def test_youtube_submissions_are_shared_with_rest(app):
    raw, _ = credential(app)
    api = app.test_client()
    auth = {'Authorization': 'Bearer ' + raw}
    payload = {'url': 'https://youtu.be/AbCdEf_1234', 'model': 'small'}
    first = api.post('/api/v1/jobs/youtube', json=payload, headers={**auth, 'Idempotency-Key': 'sermon'})
    assert first.status_code == 202
    with http_server(app) as settings:
        def submit(key, **opts):
            result = rpc(settings, raw, 'tools/call', {'name': 'transcribe_youtube',
                         'arguments': {**payload, 'idempotency_key': key, **opts}}).json()['result']
            assert not result.get('isError')
            return result['structuredContent']['job']['id']

        assert submit('sermon') == first.json['job']['id']
        live_id = submit('live', mode='live_preview')
        live = api.get('/api/v1/jobs/' + live_id, headers=auth)
        assert live.status_code == 200 and live.json['job']['status'] == 'queued'
        replay = api.post('/api/v1/jobs/youtube', json={**payload, 'mode': 'live_preview'},
                          headers={**auth, 'Idempotency-Key': 'live'})
        assert replay.status_code == 202 and replay.json['job']['id'] == live_id
    assert api.get('/api/v1/jobs', headers=auth).json['total'] == 2


def test_http_no_session_bypass_owner_isolation_and_revocation(app):
    first, _ = credential(app)
    job = create_import(app.extensions['settings'], app.extensions['sessions'], app.config['TEST_USER'].id,
                        reference(), 'auto', 'none', 'original')
    with app.extensions['sessions'].begin() as db:
        other = User(entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())), display_name='Other admin', username='other@test', role='admin')
        db.add(other)
        db.flush()
    raw, token = credential(app, other)
    with http_server(app) as settings:
        def call(name, arguments=None):
            return rpc(settings, raw, 'tools/call', {'name': name, 'arguments': arguments or {}})
        assert call('list_transcriptions').json()['result']['structuredContent']['total'] == 0
        for tool in ('get_transcription_status', 'get_transcript', 'cancel_transcription'):
            response = call(tool, {'job_id': str(job.id)})
            assert response.json()['result']['isError']
            assert 'not_found' in response.text
        with app.extensions['sessions'].begin() as db:
            db.get(ApiToken, token.id).revoked_at = utcnow()
        assert call('get_current_user').status_code == 401
        with app.extensions['sessions'].begin() as db:
            db.get(User, app.config['TEST_USER'].id).active = False
        assert rpc(settings, first, 'tools/list').status_code == 401


@pytest.fixture
def signing(app, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(jwt.PyJWKClient, 'get_signing_key_from_jwt', lambda self, raw: SimpleNamespace(key=key.public_key()))
    claims = dict(aud=CLIENT, iss=f'https://login.microsoftonline.com/{TENANT}/v2.0', tid=TENANT, oid=OBJECT,
                  sub='subject', scp=READ + ' ' + WRITE, ver='2.0', azp=str(uuid.uuid4()),
                  exp=int(time.time()) + 300, nbf=int(time.time()) - 1, iat=int(time.time()) - 1, roles=['Audio.User'])
    def sign(**changes):
        values = {**claims, **changes}
        return jwt.encode({k: v for k, v in values.items() if v is not None}, key, algorithm='RS256', headers={'kid': 'test-key'})
    return sign


@pytest.mark.parametrize('changes', [dict(aud='https://graph.microsoft.com'), dict(tid=str(uuid.uuid4())),
    dict(iss='https://attacker.example'), dict(exp=1), dict(nbf=9999999999), dict(ver='1.0'),
    dict(scp=None), dict(scp='User.Read'), dict(roles=[]), dict(roles='Audio.User'),
    dict(oid=str(uuid.uuid4())), dict(azp='invalid')])
def test_entra_rejects_wrong_resource_tenant_signature_scope_role_or_user(app, signing, changes):
    verifier = TokenVerifier(app.extensions['settings'], app.extensions['sessions'])
    assert verifier.verify(signing(**changes)) is None


def test_entra_valid_token_signature_and_readonly_scope_challenge(app, signing):
    verifier = TokenVerifier(app.extensions['settings'], app.extensions['sessions'])
    assert verifier.verify(signing()).subject == str(app.config['TEST_USER'].id)
    forged_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    claims = jwt.decode(signing(), options={'verify_signature': False})
    assert verifier.verify(jwt.encode(claims, forged_key, algorithm='RS256')) is None
    with http_server(app) as settings:
        raw = signing(scp=READ)
        assert rpc(settings, raw, 'tools/call', {'name': 'get_current_user', 'arguments': {}}).status_code == 200
        response = rpc(settings, raw, 'tools/call', {'name': 'transcribe_audio',
                       'arguments': {'file': reference(), 'idempotency_key': 'write-denied'}}).json()['result']
        assert response['isError'] and 'insufficient_scope' in response['_meta']['mcp/www_authenticate'][0]
        response = rpc(settings, raw, 'tools/call', {'name': 'cancel_transcription',
                       'arguments': {'job_id': str(uuid.uuid4())}}).json()['result']
        assert response['isError'] and 'insufficient_scope' in response['_meta']['mcp/www_authenticate'][0]
    with app.extensions['sessions']() as db:
        assert db.scalar(select(func.count()).select_from(Job)) == 0


@pytest.mark.parametrize(('changes', 'reason'), [
    (dict(aud='wrong-resource'), 'wrong_audience'),
    (dict(roles=[]), 'missing_app_role'),
    (dict(scp='User.Read'), 'missing_read_scope'),
    (dict(oid=str(uuid.uuid4())), 'user_not_registered_or_inactive'),
    (dict(exp=1), 'token_expired'),
    (dict(ver=None), 'missing_required_claim'),
])
def test_auth_diagnostics_identify_failure_without_token_or_claims(app, signing, caplog, changes, reason):
    raw = signing(**changes)
    verifier = TokenVerifier(app.extensions['settings'], app.extensions['sessions'])
    assert verifier.verify(raw) is None
    assert 'MCP authentication rejected: ' + reason in caplog.text
    assert raw not in caplog.text
    for identity in (TENANT, CLIENT, OBJECT, 'wrong-resource', 'User.Read'):
        assert identity not in caplog.text


def test_transport_diagnostics_exclude_headers_query_and_body(app, caplog):
    raw, _ = credential(app)
    caplog.set_level(logging.INFO, logger='app.mcp_diagnostics')
    with http_server(app) as settings:
        response = requests.post(settings.base_url + '/mcp?private_query=do-not-log', timeout=5,
            headers={'Authorization': 'Bearer ' + raw, 'Accept': 'application/json, text/event-stream',
                     'X-Private-Header': 'private-header-value'},
            json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {'private_body': 'private-body-value'}})
        assert response.status_code == 200
        assert rpc(settings, 'not-a-valid-token', 'tools/list').status_code == 401
    messages = '\n'.join(record.getMessage() for record in caplog.records if record.name == 'app.mcp_diagnostics')
    assert 'MCP HTTP POST /mcp status=200' in messages
    assert 'MCP HTTP POST /mcp status=401' in messages
    for sensitive in (raw, 'private_query', 'do-not-log', 'private-header-value', 'private_body', 'private-body-value'):
        assert sensitive not in messages


def test_import_concurrency_idempotency_conflicts_and_limit(app):
    settings, sessions, owner = app.extensions['settings'], app.extensions['sessions'], app.config['TEST_USER'].id
    def start(key='shared', file=None):
        return create_import(settings, sessions, owner, file or reference(), 'auto', 'none', key)
    with ThreadPoolExecutor(max_workers=4) as executor:
        jobs = list(executor.map(lambda _: start(), range(4)))
    assert len({job.id for job in jobs}) == 1
    assert 'secret=test' not in jobs[0].remote_url_ciphertext
    with pytest.raises(ServiceError, match='anderen Eingaben'):
        start(file={**reference(), 'file_name': 'different.wav'})
    start('second')
    start('third')
    with pytest.raises(ServiceError) as exc:
        start('fourth')
    assert exc.value.status == 429
    assert start().id == jobs[0].id


def test_rest_idempotency_reuses_job_secret_and_cleans_duplicate_files(app, audio_bytes):
    raw, _ = credential(app)
    headers = {'Authorization': 'Bearer ' + raw, 'Idempotency-Key': 'rest-retry'}
    def upload(language='de'):
        return app.test_client().post('/api/v1/jobs', headers=headers, data={
            'audio': (io.BytesIO(audio_bytes), 'test.wav'), 'language': language, 'webhook_url': 'https://example.com/hook'})
    first, second = upload(), upload()
    assert first.status_code == second.status_code == 202
    assert first.json['job']['id'] == second.json['job']['id']
    assert first.json['webhook_signing_secret'] == second.json['webhook_signing_secret']
    assert upload('fr').status_code == 409
    assert len(list(app.extensions['settings'].data_dir.glob('recordings/*'))) == 1


def test_settings_page_requires_login_and_shows_exact_scopes(app, client):
    assert app.test_client().get('/settings/mcp').status_code == 303
    page = client.get('/settings/mcp')
    assert page.status_code == 200
    assert 'http://localhost:5050/mcp/Transcriptions.Write' in page.text
    assert 'initial-test-secret' not in page.text
