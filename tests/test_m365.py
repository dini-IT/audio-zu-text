# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import re
import threading
import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from app.backfill import backfill
from app.graph import GraphClient
from app.m365_auth import M365Error, access_token, cipher, decrypt
from app.models import EntraIdentity, BrowserSession, IntegrationConfig, Job, M365Connection, Transcript, User
from conftest import sign_in
from app.queue import claim_job
from app.storage import job_dir
from app.worker import process_job

TENANT = '11111111-1111-1111-1111-111111111111'
CLIENT = '22222222-2222-2222-2222-222222222222'
OBJECT = '33333333-3333-3333-3333-333333333333'
ITEM = dict(id='audio1', name='Meeting.wav', size=32044, file={}, eTag='version1',
            webUrl='https://example.sharepoint.com/Meeting.wav')


@pytest.fixture
def connected(app, client, token):
    settings, sessions = app.extensions['settings'], app.extensions['sessions']
    response = client.post('/m365/settings', data=dict(csrf_token=token, tenant_id=TENANT,
        client_id=CLIENT, client_secret='private-client-secret'))
    assert response.status_code == 303
    with sessions.begin() as db:
        connection = M365Connection(owner_id=app.config['TEST_USER'].id, tenant_id=TENANT, client_id=CLIENT, object_id=OBJECT,
            display_name='Test Person', username='person@example.test', home_account_id='home-account',
            cache_ciphertext=cipher(settings).encrypt(b'{}').decode())
        db.add(connection)
        db.flush()
        connection_id = connection.id
    return connection_id


@pytest.fixture
def graph(monkeypatch):
    class FakeGraph:
        item_value = ITEM.copy()
        response = {'value': [ITEM, dict(id='folder1', name='Aufnahmen', folder={}),
                              dict(id='pdf', name='Notes.pdf', file={})]}
        paths = []
        def __init__(self, *args): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self, path):
            self.paths.append(path)
            if path == '/me/drive': return dict(id='drive1')
            if path == '/drives/library1': return dict(driveType='documentLibrary')
            return self.response
        def item(self, *args): return self.item_value.copy()
    monkeypatch.setattr('app.m365_routes.GraphClient', FakeGraph)
    monkeypatch.setattr('app.m365_routes.access_token', lambda *args: 'secret-access-token')
    return FakeGraph


def enqueue(client, token):
    listing = client.get('/m365/api/browse')
    assert listing.status_code == 200
    selection = next(item['selection'] for item in listing.json['items'] if item['kind'] == 'audio')
    return client.post('/m365/api/jobs', json=dict(selections=[selection], language='de', speakers='none'),
                       headers={'X-CSRFToken': token})


def test_settings_encrypt_secret_and_server_session(app, client, token, connected):
    with app.extensions['sessions']() as db:
        config = db.get(IntegrationConfig, 1)
        assert 'private-client-secret' not in config.secret_ciphertext
        assert decrypt(app.extensions['settings'], config.secret_ciphertext) == 'private-client-secret'
        records = db.scalars(select(BrowserSession)).all()
        assert records and all('connection_id' not in record.payload for record in records)
    page = client.get('/m365/settings').get_data(as_text=True)
    assert 'private-client-secret' not in page and 'person@example.test' in page
    assert str(connected) not in client.get_cookie('session').value
    # Rotating the session identifier keeps existing CSRF tokens usable.
    assert client.post('/m365/settings', data=dict(csrf_token=token, tenant_id=TENANT,
        client_id=CLIENT, client_secret='')).status_code == 303


def test_browse_filters_audio_and_search_is_encoded(client, connected, graph):
    response = client.get('/m365/api/browse', query_string={'q': "John's & meeting"})
    assert response.status_code == 200
    assert [item['kind'] for item in response.json['items']] == ['audio', 'folder']
    assert "John%27%27s%20%26%20meeting" in graph.paths[-1]
    assert client.get('/m365/api/browse?drive=somebody-else').status_code == 400
    assert client.get('/m365').status_code == 200


def test_sharepoint_sites_libraries_and_folder(client, connected, graph):
    graph.response = {'value': [dict(id='site1', displayName='Team') ]}
    assert client.get('/m365/api/browse?source=sharepoint').json['kind'] == 'sites'
    assert graph.paths[-1] == '/sites?search=%2A'
    graph.response = {'value': [dict(id='library1', name='Dokumente')]}
    assert client.get('/m365/api/browse?source=sharepoint&site=site1').json['kind'] == 'drives'
    assert graph.paths[-1] == '/sites/site1/drives'
    graph.response = {'value': [ITEM]}
    assert client.get('/m365/api/browse?source=sharepoint&site=site1&drive=library1&folder=folder1').json['kind'] == 'files'
    assert graph.paths[-1] == '/drives/library1/items/folder1/children'


def test_pagination_is_bound_to_search_and_account(client, connected, graph):
    graph.response = {'value': [], '@odata.nextLink': 'https://graph.microsoft.com/v1.0/drives/drive1/root/children?$skiptoken=secret'}
    cursor = client.get('/m365/api/browse').json['next']
    assert client.get('/m365/api/browse', query_string=dict(cursor=cursor)).status_code == 200
    assert '$skiptoken=secret' in graph.paths[-1]
    assert client.get('/m365/api/browse', query_string=dict(cursor=cursor, q='other')).status_code == 400
    assert client.get('/m365/api/browse', query_string=dict(cursor=cursor + 'tampered')).status_code == 400


def test_enqueue_is_idempotent_and_rejects_changed_file(app, client, token, connected, graph):
    first, second = enqueue(client, token), enqueue(client, token)
    assert first.status_code == second.status_code == 201
    assert first.json['jobs'][0]['id'] == second.json['jobs'][0]['id']
    assert second.json['jobs'][0]['existing']
    with app.extensions['sessions']() as db:
        job = db.scalar(select(Job))
        assert job.source == 'onedrive' and job.connection_id == connected and job.status == 'queued'
    graph.item_value = {**ITEM, 'eTag': 'version2'}
    assert enqueue(client, token).status_code == 409


def test_other_account_cannot_see_download_retry_or_select(app, client, token, connected, graph):
    listing = client.get('/m365/api/browse').json
    location = enqueue(client, token).json['jobs'][0]['url']
    with app.extensions['sessions'].begin() as db:
        user = User(entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())), display_name='Other', username='other@example.test')
        db.add(user); db.flush()
        other = M365Connection(owner_id=user.id, tenant_id=TENANT, client_id=CLIENT, object_id=user.entra.object_id,
            display_name='Other', username='other@example.test', home_account_id='other',
            cache_ciphertext=cipher(app.extensions['settings']).encrypt(b'{}').decode())
        db.add(other); db.flush(); other_id = other.id
    sign_in(client, user)
    assert client.get('/api/jobs').json['total'] == 0
    assert client.get(location).status_code == 404
    assert client.get(location + '/files/audio').status_code == 404
    assert client.get(location + '/files/txt').status_code == 404
    assert client.post(location + '/retry', data={'csrf_token':token}).status_code == 404
    assert client.post('/m365/api/jobs', json=dict(selections=[listing['items'][0]['selection']]),
        headers={'X-CSRFToken':token}).status_code == 400


def test_disconnect_drops_tokens_and_rejects_cloud_requests(app, client, token, connected, graph):
    result = enqueue(client, token).json['jobs'][0]
    with app.extensions['sessions'].begin() as db:
        job = db.get(Job, uuid.UUID(result['id'])); job.status = 'completed'
        db.add(Transcript(job_id=job.id, text_content='Still mine', html_content='<p>Still mine</p>'))
    assert client.post('/m365/disconnect', data={'csrf_token':token}).status_code == 303
    assert client.get('/m365/api/browse').status_code == 401
    assert client.get('/api/jobs').json['total'] == 1
    assert client.get(result['url'] + '/files/txt').data == b'Still mine'
    assert client.get(result['url'] + '/files/html').status_code == 200
    with app.extensions['sessions']() as db:
        assert db.get(M365Connection, connected).cache_ciphertext is None
        assert db.scalar(select(Job)) is not None


@pytest.mark.parametrize('owner_conflict', [False, True])
def test_login_flow_and_callback_are_one_use(app, client, token, connected, monkeypatch, owner_conflict):
    class FakeMSAL:
        def initiate_auth_code_flow(self, scopes, **kwargs):
            assert kwargs['redirect_uri'] == 'http://localhost:5050/m365/callback'
            assert kwargs['response_mode'] == 'query'
            return {'state':'expected', 'auth_uri':'https://login.microsoftonline.com/example', 'code_verifier':'private-pkce'}
        def acquire_token_by_auth_code_flow(self, flow, args):
            if args.get('state') != flow['state']: raise ValueError('bad state')
            return dict(access_token='private-token', id_token_claims=dict(tid=TENANT, oid=OBJECT, name='Person',
                aud=CLIENT, iss=f'https://login.microsoftonline.com/{TENANT}/v2.0', exp=time.time() + 3600))
        def get_accounts(self):
            return [dict(local_account_id=OBJECT, realm=TENANT, username='person@example.test', home_account_id='home-account')]
    monkeypatch.setattr('app.m365_routes.make_msal', lambda *args: FakeMSAL())
    assert client.post('/m365/connect').status_code == 400
    assert client.post('/m365/connect', data={'csrf_token':token}).status_code == 302
    assert 'private-pkce' not in client.get_cookie('session').value
    assert client.get('/m365/callback?state=wrong').status_code == 303
    with client.session_transaction() as browser: assert 'graph_flow' not in browser
    client.post('/m365/connect', data={'csrf_token':token})
    if owner_conflict:
        with app.extensions['sessions'].begin() as db:
            other = User(entra=EntraIdentity(tenant_id=TENANT, object_id=str(uuid.uuid4())),
                         display_name='Other', username='person@example.test')
            db.add(other)
            db.flush()
            db.get(M365Connection, connected).owner_id = other.id
        assert client.get('/m365/callback?state=expected').location == '/m365/settings'
        with app.extensions['sessions']() as db:
            disputed = db.get(M365Connection, connected)
            assert disputed.owner_id == other.id and disputed.cache_ciphertext is None
        assert client.get('/api/jobs').status_code == 200
    else:
        assert client.get('/m365/callback?state=expected').location == '/m365/'
    assert client.get('/m365/callback?state=expected').location == '/m365/settings'


def test_graph_callback_rejects_another_microsoft_identity(app, client, token, connected, monkeypatch):
    class FakeMSAL:
        def initiate_auth_code_flow(self, *args, **kwargs):
            return dict(state='expected', auth_uri='https://login.microsoftonline.com/test')
        def acquire_token_by_auth_code_flow(self, *args):
            return dict(access_token='private', id_token_claims=dict(tid=TENANT, oid=str(uuid.uuid4()),
                aud=CLIENT, iss=f'https://login.microsoftonline.com/{TENANT}/v2.0', exp=time.time()+3600))
        def get_accounts(self):
            pytest.fail('Another identity must be rejected before its token cache is saved')
    monkeypatch.setattr('app.m365_routes.make_msal', lambda *args:FakeMSAL())
    client.post('/m365/connect', data={'csrf_token':token})
    response = client.get('/m365/callback?state=expected', follow_redirects=True)
    assert 'dasselbe Microsoft-Konto' in response.text
    assert client.get('/api/jobs').status_code == 200
    with app.extensions['sessions']() as db:
        assert len(db.scalars(select(M365Connection)).all()) == 1


def test_session_connection_id_cannot_select_another_users_cache(app, client, connected):
    with client.session_transaction() as browser:
        browser['connection_id'] = str(uuid.uuid4())
    with app.test_request_context('/'):
        from flask import g
        from app.m365_routes import current_connection
        g.user = app.config['TEST_USER']
        assert current_connection().id == connected


def test_existing_transcripts_backfill_then_download_without_files(app, client, upload):
    location = upload().json['url']
    settings, sessions = app.extensions['settings'], app.extensions['sessions']
    with sessions.begin() as db:
        job = db.scalar(select(Job)); job.status = 'completed'; job_id = job.id
    directory = job_dir(settings, job_id)
    (directory / 'transcript.html').write_text('<html><body><p>Altes Ergebnis.</p></body></html>')
    assert backfill(settings, sessions) == {'imported':1, 'missing':[]}
    assert backfill(settings, sessions) == {'imported':0, 'missing':[]}
    (directory / 'transcript.html').unlink()
    assert b'Altes Ergebnis.' in client.get(location + '/files/txt').data
    assert b'<html>' in client.get(location + '/files/html').data


def test_cloud_worker_imports_validates_and_commits_transcript(app, client, token, connected, graph, audio_bytes, monkeypatch):
    job_id = uuid.UUID(enqueue(client, token).json['jobs'][0]['id'])
    class DownloadGraph(graph):
        def download(self, drive, item, destination, limit, expected_size, tick, stop):
            tick(); destination.write_bytes(audio_bytes)
            return hashlib.sha256(audio_bytes).hexdigest()
    monkeypatch.setattr('app.import_audio.GraphClient', DownloadGraph)
    monkeypatch.setattr('app.import_audio.access_token', lambda *args:'token')
    def cli(command, log, tick, *args):
        tick(); Path(command[5]).write_text('<html><body>Cloud-Aufnahme.</body></html>')
        log.write_text('Transcription completed successfully!'); return 0
    monkeypatch.setattr('app.worker.run_process', cli)
    settings, sessions = app.extensions['settings'], app.extensions['sessions']
    job = claim_job(sessions)
    assert job.status == 'importing'
    process_job(settings, sessions, job, lambda:None, threading.Event())
    with sessions() as db:
        saved = db.get(Job, job_id)
        assert saved.status == 'completed' and saved.duration_seconds == 1
        assert saved.audio_sha256 == hashlib.sha256(audio_bytes).hexdigest()
        assert db.get(Transcript, job_id).text_content == 'Cloud-Aufnahme.\n'
    assert (job_dir(settings, job_id) / 'original.wav').read_bytes() == audio_bytes


@pytest.mark.parametrize('failure', ['changed_before', 'changed_after', 'no_access', 'bad_audio'])
def test_cloud_worker_never_publishes_failed_import(app, client, token, connected, graph, monkeypatch, failure):
    job_id = uuid.UUID(enqueue(client, token).json['jobs'][0]['id'])
    class BrokenGraph(graph):
        reads = 0
        def item(self, *args):
            self.reads += 1
            if failure == 'no_access': raise M365Error('Kein Zugriff.', 403)
            version = 'version2' if failure == 'changed_before' or (failure == 'changed_after' and self.reads > 1) else 'version1'
            return {**ITEM, 'eTag':version}
        def download(self, drive, item, destination, *args):
            destination.write_bytes(b'not real audio'); return 'digest'
    monkeypatch.setattr('app.import_audio.GraphClient', BrokenGraph)
    monkeypatch.setattr('app.import_audio.access_token', lambda *args:'token')
    monkeypatch.setattr('app.worker.run_process', lambda *args:pytest.fail('CLI must not run for invalid imports'))
    settings, sessions = app.extensions['settings'], app.extensions['sessions']
    process_job(settings, sessions, claim_job(sessions), lambda:None, threading.Event())
    with sessions() as db:
        saved = db.get(Job, job_id)
        assert saved.status == 'failed' and not saved.imported_at
        assert db.get(Transcript, job_id) is None
    assert not (job_dir(settings, job_id) / 'original.wav').exists()
    assert not list(job_dir(settings, job_id).glob('attempts/*/source.part'))


def test_refresh_uses_exact_account_and_persists_encrypted_cache(app, connected, monkeypatch):
    class FakeMSAL:
        def __init__(self, cache): self.cache = cache
        def get_accounts(self):
            return [dict(home_account_id='other', local_account_id='other', realm=TENANT),
                    dict(home_account_id='home-account', local_account_id=OBJECT, realm=TENANT)]
        def acquire_token_silent(self, scopes, account):
            assert account['local_account_id'] == OBJECT
            self.cache.deserialize('{"refresh_marker":"rotated-secret"}')
            self.cache.has_state_changed = True
            return {'access_token':'refreshed-token'}
    monkeypatch.setattr('app.m365_auth.make_msal', lambda config, cache:FakeMSAL(cache))
    settings, sessions = app.extensions['settings'], app.extensions['sessions']
    assert access_token(settings, sessions, connected) == 'refreshed-token'
    with sessions() as db:
        value = db.get(M365Connection, connected).cache_ciphertext
        assert 'rotated-secret' not in value
        assert 'rotated-secret' in decrypt(settings, value)


def test_expired_microsoft_session_requests_reconnection(app, connected, monkeypatch):
    class FakeMSAL:
        def get_accounts(self): return [dict(home_account_id='home-account', local_account_id=OBJECT, realm=TENANT)]
        def acquire_token_silent(self, *args, **kwargs): return None
    monkeypatch.setattr('app.m365_auth.make_msal', lambda *args:FakeMSAL())
    with pytest.raises(M365Error) as error:
        access_token(app.extensions['settings'], app.extensions['sessions'], connected)
    assert error.value.status == 401


class Response:
    def __init__(self, status=200, headers=None, chunks=None):
        self.status_code, self.headers, self.chunks = status, headers or {}, chunks or [b'abc']
    def close(self): pass
    def iter_content(self, **kwargs): return iter(self.chunks)


class HTTP:
    def __init__(self, responses): self.responses, self.calls = iter(responses), []
    def get(self, url, **kwargs): self.calls.append((url,kwargs)); return next(self.responses)
    def close(self): pass


def test_download_never_forwards_bearer_to_storage(tmp_path):
    http = HTTP([Response(302, {'Location':'https://example.sharepoint.com/download?secret=sas'}), Response()])
    result = GraphClient('private-bearer', http).download('drive', 'item', tmp_path/'part', 10, 3, lambda:None, threading.Event())
    assert result == hashlib.sha256(b'abc').hexdigest()
    assert http.calls[0][1]['headers']['Authorization'] == 'Bearer private-bearer'
    assert http.calls[1][1]['headers'] == {}
    assert all(not call[1]['allow_redirects'] for call in http.calls)


@pytest.mark.parametrize('response,limit,expected', [
    (Response(302, {'Location':'https://attacker.invalid/file'}), 10, 3),
    (Response(302, {'Location':'http://127.0.0.1/file'}), 10, 3),
    (Response(headers={'Content-Length':'999'}), 10, 3),
    (Response(chunks=[b'a'*11]), 10, 11),
    (Response(chunks=[b'ab']), 10, 3),
])
def test_invalid_or_oversized_download_fails(tmp_path, response, limit, expected):
    with pytest.raises(M365Error):
        GraphClient('token', HTTP([response])).download('drive','item',tmp_path/'part',limit,expected,lambda:None,threading.Event())


@pytest.mark.parametrize('status', [401,403,404,429])
def test_graph_errors_are_actionable_without_token_disclosure(status):
    with pytest.raises(M365Error) as exc:
        GraphClient('private-token', HTTP([Response(status, {'Retry-After':'90'})])).get('/me/drive')
    assert exc.value.status == status and 'private-token' not in str(exc.value)


def test_graph_throttle_retries_with_server_delay(monkeypatch):
    waits=[]
    monkeypatch.setattr('app.graph.time.sleep', waits.append)
    http=HTTP([Response(429, {'Retry-After':'2'}), Response()])
    assert GraphClient('token', http).request('/me/drive').status_code == 200
    assert waits == [2] and len(http.calls) == 2
