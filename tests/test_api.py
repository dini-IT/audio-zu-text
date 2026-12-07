# SPDX-License-Identifier: AGPL-3.0-only
import io
import re
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.api_tokens import issue_token, token_digest
from app.manage import configure
from app.models import EntraIdentity, ApiToken, Job, Transcript, User, utcnow
from conftest import CLIENT, TENANT


@pytest.fixture
def bearer(app):
    raw, credential = issue_token(app.extensions['settings'], app.extensions['sessions'], app.config['TEST_USER'], 'Test API', 90)
    return {'Authorization': 'Bearer ' + raw}, credential, raw


def create_audio(app, bearer, audio_bytes, **fields):
    return app.test_client().post('/api/v1/jobs', headers=bearer[0], data={
        'audio': (io.BytesIO(audio_bytes), 'API.wav'), **fields})


def test_cookie_is_not_api_auth_and_bearer_is_not_browser_auth(app, client, bearer, audio_bytes):
    assert client.get('/api/v1/me').status_code == 401
    assert client.post('/api/v1/jobs', data={'audio': (io.BytesIO(audio_bytes), 'test.wav')}).status_code == 401
    response = app.test_client().get('/api/v1/me', headers=bearer[0])
    assert response.status_code == 200 and response.json['id'] == str(app.config['TEST_USER'].id)
    assert app.test_client().get('/settings/api', headers=bearer[0]).status_code == 303
    invalid = app.test_client().get('/api/v1/me', headers={'Authorization': 'Bearer invalid'})
    assert invalid.status_code == 401 and invalid.headers['WWW-Authenticate'].startswith('Bearer ')


def test_upload_status_audio_and_database_transcript(app, bearer, audio_bytes):
    response = create_audio(app, bearer, audio_bytes, language='de')
    assert response.status_code == 202
    job = response.json['job']
    assert job['status'] == 'queued' and job['duration_seconds'] == 1
    assert response.headers['Location'].endswith('/api/v1/jobs/' + job['id'])
    api = app.test_client()
    path = '/api/v1/jobs/' + job['id']
    assert api.get(path, headers=bearer[0]).status_code == 200
    assert api.get(path + '/audio', headers=bearer[0]).data == audio_bytes
    assert api.get(path + '/transcript', headers=bearer[0]).status_code == 409
    with app.extensions['sessions'].begin() as db:
        record = db.get(Job, uuid.UUID(job['id']))
        record.status = 'completed'
        db.add(Transcript(job_id=record.id, text_content='Datenbanktext', html_content='<html>Text</html>'))
    assert api.get(path + '/transcript', headers=bearer[0]).data == b'Datenbanktext'
    assert api.get(path + '/transcript?format=html', headers=bearer[0]).headers['Content-Disposition'].startswith('attachment;')
    assert api.get(path + '/transcript?format=pdf', headers=bearer[0]).status_code == 400
    assert api.get('/api/v1/jobs', headers=bearer[0]).json['total'] == 1


def test_api_owner_isolation_including_administrators(app, bearer, audio_bytes):
    first = create_audio(app, bearer, audio_bytes).json['job']['id']
    with app.extensions['sessions'].begin() as db:
        other = User(entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())), display_name='Other', username='other@test', role='admin')
        db.add(other)
        db.flush()
    raw, _ = issue_token(app.extensions['settings'], app.extensions['sessions'], other, 'Other API')
    headers = {'Authorization': 'Bearer ' + raw}
    api = app.test_client()
    for suffix in ['', '/audio', '/transcript']:
        assert api.get('/api/v1/jobs/' + first + suffix, headers=headers).status_code == 404
    assert api.get('/api/v1/jobs', headers=headers).json['total'] == 0


def test_tokens_are_hashed_expire_and_obey_user_lock(app, bearer):
    headers, credential, raw = bearer
    with app.extensions['sessions']() as db:
        token = db.get(ApiToken, credential.id)
        assert token.token_hash == token_digest(raw) and raw not in token.token_hash
    with app.extensions['sessions'].begin() as db:
        db.get(User, credential.owner_id).active = False
    assert app.test_client().get('/api/v1/me', headers=headers).status_code == 401
    with app.extensions['sessions'].begin() as db:
        db.get(User, credential.owner_id).active = True
        db.get(ApiToken, credential.id).expires_at = utcnow() - timedelta(seconds=1)
    assert app.test_client().get('/api/v1/me', headers=headers).status_code == 401


def test_token_ui_csrf_one_time_display_and_revocation(app, client):
    page = client.get('/settings/api')
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', page.text).group(1)
    assert client.post('/settings/api', data={'name': 'Automation', 'days': '90'}).status_code == 400
    response = client.post('/settings/api', data={'csrf_token': csrf, 'name': 'Automation', 'days': '90'})
    assert response.status_code == 201
    raw = re.search(r'dit_[A-Za-z0-9_-]{43}', response.text).group()
    assert raw not in client.get('/settings/api').text
    with app.extensions['sessions']() as db:
        token = db.scalar(select(ApiToken).where(ApiToken.token_hash == token_digest(raw)))
    headers = {'Authorization': 'Bearer ' + raw}
    assert app.test_client().get('/api/v1/me', headers=headers).status_code == 200
    assert client.post('/settings/api/' + str(token.id) + '/revoke', data={'csrf_token': csrf}).status_code == 303
    assert app.test_client().get('/api/v1/me', headers=headers).status_code == 401


def test_configuration_change_permanently_revokes_tokens(app, bearer):
    configure(app.extensions['settings'], app.extensions['sessions'], TENANT, str(uuid.uuid4()), 'new-secret')
    configure(app.extensions['settings'], app.extensions['sessions'], TENANT, CLIENT, 'initial-secret')
    assert app.test_client().get('/api/v1/me', headers=bearer[0]).status_code == 401


def test_user_cannot_revoke_another_users_token(app, client, token):
    with app.extensions['sessions'].begin() as db:
        other = User(entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())), display_name='Other', username='other@test', role='user')
        db.add(other)
        db.flush()
    raw, record = issue_token(app.extensions['settings'], app.extensions['sessions'], other, 'Private token')
    assert client.post('/settings/api/' + str(record.id) + '/revoke', data={'csrf_token': token}).status_code == 404
    assert app.test_client().get('/api/v1/me', headers={'Authorization': 'Bearer ' + raw}).status_code == 200


@pytest.mark.parametrize('fields', [{'language': 'invalid'}, {'speakers': '9'}, {'webhook_url': 'http://example.com/hook'},
    {'webhook_url': 'https://127.0.0.1/hook'}, {'webhook_url': 'https://user:pass@example.com/hook'},
    {'webhook_url': 'https://example.com/#fragment'}, {'webhook_url': 'https://example.com', 'webhook_secret': 'short'},
    {'webhook_secret': 'x' * 32}])
def test_invalid_upload_options_do_not_create_job(app, bearer, audio_bytes, fields):
    response = create_audio(app, bearer, audio_bytes, **fields)
    assert response.status_code == 400 and 'error' in response.json
    assert app.test_client().get('/api/v1/jobs', headers=bearer[0]).json['total'] == 0


def test_api_rejects_fake_audio_and_oversize(app, bearer):
    response = app.test_client().post('/api/v1/jobs', headers=bearer[0], data={'audio': (io.BytesIO(b'bad'), 'fake.mp3')})
    assert response.status_code == 400
    response = app.test_client().post('/api/v1/jobs', headers=bearer[0], data={'audio': (io.BytesIO(b'x' * (1024 * 1024 + 1)), 'big.wav')})
    assert response.status_code == 413
    assert not list(app.extensions['settings'].data_dir.glob('recordings/*'))


def test_openapi_and_multipart_contract(app, bearer):
    api = app.test_client()
    document = api.get('/api/v1/openapi.json', headers=bearer[0]).json
    assert document['openapi'] == '3.1.0'
    assert document['servers'][0]['url'].endswith('/api/v1')
    assert '/jobs' in document['paths'] and document['security'] == [{'bearerAuth': []}]
    youtube = document['paths']['/jobs/youtube']['post']
    schema = youtube['requestBody']['content']['application/json']['schema']
    assert schema['required'] == ['url']
    assert set(schema['properties']['mode']['enum']) == {'after_stream', 'live_preview'}
    assert 'Location' in youtube['responses']['202']['headers']
    assert api.post('/api/v1/jobs', headers=bearer[0], json={}).status_code == 415


def test_youtube_submission_status_and_idempotency(app, bearer):
    api = app.test_client()
    path = '/api/v1/jobs/youtube'
    payload = {'url': 'https://youtu.be/AbCdEf_1234'}
    assert api.post(path, json=payload).status_code == 401
    headers = {**bearer[0], 'Idempotency-Key': 'sermon'}
    response = api.post(path, json=payload, headers=headers)
    assert response.status_code == 202
    job = response.json['job']
    assert (job['status'], job['language'], job['speakers'], job['model']) == ('queued', 'auto', 'none', app.extensions['settings'].model)
    assert response.headers['Location'] == job['status_url']
    assert api.get('/api/v1/jobs/' + job['id'], headers=headers).json['job'] == job
    canonical = 'https://www.youtube.com/watch?v=AbCdEf_1234'
    with app.extensions['sessions']() as db:
        stored = db.get(Job, uuid.UUID(job['id']))
        assert (stored.owner_id, stored.source, stored.source_url) == (app.config['TEST_USER'].id, 'youtube', canonical)
    replay = api.post(path, json={'url': canonical}, headers=headers)
    assert replay.status_code == 202 and replay.json['job']['id'] == job['id']
    assert api.post(path, json={**payload, 'mode': 'live_preview'}, headers=headers).status_code == 409
    opts = {**payload, 'mode': 'live_preview', 'language': 'de', 'speakers': '2', 'model': 'small'}
    live = api.post(path, json=opts, headers=bearer[0])
    assert live.status_code == 202
    with app.extensions['sessions']() as db:
        stored = db.get(Job, uuid.UUID(live.json['job']['id']))
        assert (stored.source, stored.language, stored.speakers, stored.model) == ('youtube_live', 'de', '2', 'small')


def test_youtube_requires_a_valid_json_request(app, bearer):
    api = app.test_client()
    path = '/api/v1/jobs/youtube'
    valid = {'url': 'https://youtu.be/AbCdEf_1234'}
    assert api.post(path, headers=bearer[0], data=valid).status_code == 415
    assert api.post(path, headers=bearer[0], json={'url': 'x' * 16384}).status_code == 413
    assert api.post(path, headers=bearer[0], data='{', content_type='application/json').status_code == 400
    for body in [[], {}, {'url': 'https://example.com/video'}, {**valid, 'language': []},
                 {**valid, 'mode': 'invalid'}, {**valid, 'model': 'auto'}, {**valid, 'owner_id': 'other'}]:
        response = api.post(path, headers=bearer[0], json=body)
        assert response.status_code == 400 and response.json['error']
    assert api.get('/api/v1/jobs', headers=bearer[0]).json['total'] == 0


def test_public_docs_do_not_expose_protected_routes(app, bearer):
    anonymous = app.test_client()
    for path in ['/api', '/api/']:
        response = anonymous.get(path)
        assert response.status_code == 200 and response.mimetype == 'text/html'
        assert 'API-Dokumentation' in response.text
    public = anonymous.get('/api/openapi.json')
    assert public.status_code == 200
    authenticated = anonymous.get('/api/v1/openapi.json', headers=bearer[0])
    assert public.json == authenticated.json
    assert public.json['servers'] == [{'url': 'http://localhost:5050/api/v1'}]
    for path in ['/api/jobs', '/api/v1/me', '/api/v1/jobs', '/api/v1/openapi.json']:
        assert anonymous.get(path).status_code == 401
    assert anonymous.post('/api/v1/jobs', json={}).status_code == 401


def test_docs_keep_domain_policy_and_cannot_override_spec(app):
    anonymous = app.test_client()
    response = anonymous.get('/api?url=https://example.com/untrusted.json')
    policy = response.headers['Content-Security-Policy']
    assert 'script-src http://localhost:5050;' in policy
    assert 'connect-src http://localhost:5050;' in policy
    assert "'unsafe-inline'" not in policy and "'unsafe-eval'" not in policy
    assert 'example.com' not in response.text
    # Every linked executable/style asset is hosted by this app and anonymously available.
    assets = re.findall(r'(?:src|href)="(/static/[^"]+)"', response.text)
    assert assets
    for path in assets:
        assert anonymous.get(path).status_code == 200
    assert anonymous.get('/api', headers={'Host': 'attacker.test'}).status_code == 400
