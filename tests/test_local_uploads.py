# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from itsdangerous import TimestampSigner
from sqlalchemy import func, select

from app.local_uploads import prepare, signer
from app.models import Job, User
from app.services import JobService
from test_mcp import credential, http_server, rpc, signing


def args(audio):
    return dict(filename='WhatsApp Audio.opus', size_bytes=len(audio),
                sha256=hashlib.sha256(audio).hexdigest(), idempotency_key='local-audio-test',
                language='auto', speakers='none')


def grant(app, audio):
    return prepare(JobService(app.extensions['settings'], app.extensions['sessions'],
                             app.config['TEST_USER'].id), **args(audio))


def post(app, ticket, audio, **kwargs):
    return app.test_client().post('/mcp-audio-upload', data=audio,
        headers={'X-Audio-Upload-Token': ticket['upload_token']},
        content_type='application/octet-stream', **kwargs)


def test_authenticated_mcp_grant_then_raw_upload_and_retry(app, audio_bytes):
    raw, _ = credential(app)
    with http_server(app) as settings:
        result = rpc(settings, raw, 'tools/call', {'name': 'prepare_audio_upload',
                    'arguments': args(audio_bytes)}).json()['result']
        assert not result.get('isError')
        ticket = result['structuredContent']
        assert ticket['upload_url'] == settings.base_url + '/mcp-audio-upload'
        assert ticket['expires_in_seconds'] == 600
        assert raw not in str(ticket)
    first = post(app, ticket, audio_bytes)
    assert first.status_code == 202, first.text
    assert post(app, ticket, audio_bytes).json['job']['id'] == first.json['job']['id']
    with app.extensions['sessions']() as db:
        job = db.get(Job, uuid.UUID(first.json['job']['id']))
        assert job.owner_id == app.config['TEST_USER'].id
        assert job.filename == 'WhatsApp Audio.opus' and job.source == 'mcp'
        assert db.scalar(select(func.count(Job.id))) == 1


def test_no_browser_or_anonymous_bypass(app, client, audio_bytes):
    for caller in [client, app.test_client()]:
        assert caller.post('/mcp-audio-upload', data=audio_bytes).status_code == 401
    ticket = grant(app, audio_bytes)
    ticket['upload_token'] += 'tampered'
    assert post(app, ticket, audio_bytes).status_code == 401


def test_file_bound_and_expiring(app, audio_bytes, monkeypatch):
    ticket = grant(app, audio_bytes)
    assert post(app, ticket, audio_bytes[:-1]).status_code == 400
    changed = b'X' + audio_bytes[1:]
    assert post(app, ticket, changed).status_code == 400
    now = TimestampSigner.get_timestamp
    monkeypatch.setattr(TimestampSigner, 'get_timestamp', lambda self: now(self) + 601)
    assert post(app, ticket, audio_bytes).status_code == 401
    with app.extensions['sessions']() as db:
        assert db.scalar(select(func.count(Job.id))) == 0


def test_inactive_owner_revokes_grant(app, audio_bytes):
    ticket = grant(app, audio_bytes)
    with app.extensions['sessions'].begin() as db:
        db.get(User, app.config['TEST_USER'].id).active = False
    assert post(app, ticket, audio_bytes).status_code == 403


def test_readonly_cannot_issue_grant(app, audio_bytes, signing):
    from app.mcp_auth import READ
    with http_server(app) as settings:
        result = rpc(settings, signing(scp=READ), 'tools/call',
                     {'name': 'prepare_audio_upload', 'arguments': args(audio_bytes)}).json()['result']
        assert result['isError']


def test_concurrent_retry_creates_one_job(app, audio_bytes):
    ticket = grant(app, audio_bytes)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: post(app, ticket, audio_bytes), range(2)))
    assert all(r.status_code == 202 for r in results)
    assert results[0].json['job']['id'] == results[1].json['job']['id']


def test_grant_does_not_authenticate_other_routes(app, audio_bytes):
    ticket = grant(app, audio_bytes)
    response = app.test_client().get('/api/v1/me',
        headers={'Authorization': 'Bearer ' + ticket['upload_token']})
    assert response.status_code == 401


def test_client_change_revokes_grant(app, audio_bytes):
    from app.models import IntegrationConfig
    ticket = grant(app, audio_bytes)
    with app.extensions['sessions'].begin() as db:
        db.get(IntegrationConfig, 1).client_id = str(uuid.uuid4())
    assert post(app, ticket, audio_bytes).status_code == 401
