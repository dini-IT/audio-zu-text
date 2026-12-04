# SPDX-License-Identifier: AGPL-3.0-only
import io
import re
import time
import uuid

import pytest
from flask import Response, request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.auth import identity_from_claims
from app.m365_auth import M365Error, cipher, load_config
from app.manage import configure
from app.models import AuditEvent, BrowserSession, IntegrationConfig, Job, M365Connection, Transcript, User
from app.queue import claim_job
from app.storage import job_dir
from conftest import CLIENT, OBJECT, TENANT, sign_in


def csrf(client, path='/auth/login'):
    return re.search(r'name="csrf-token" content="([^"]+)"', client.get(path).text).group(1)


def new_user(app, role='user'):
    with app.extensions['sessions'].begin() as db:
        user = User(tenant_id=TENANT, object_id=str(uuid.uuid4()), display_name='Second Person',
                    username='second@example.test', role=role)
        db.add(user); db.flush()
        return user


def claims(**changes):
    return dict(tid=TENANT, oid=OBJECT, aud=CLIENT, iss=f'https://login.microsoftonline.com/{TENANT}/v2.0',
                exp=time.time() + 7200, roles=['Audio.User'], name='Person', preferred_username='person@example.test', **changes)


@pytest.fixture
def oidc(monkeypatch):
    class MSAL:
        identity = claims()
        def initiate_auth_code_flow(self, scopes, **kwargs):
            assert scopes == []  # App login never requests Graph or offline access.
            assert kwargs['redirect_uri'].endswith('/auth/callback')
            assert kwargs['response_mode'] == 'query'
            return dict(auth_uri='https://login.microsoftonline.com/test', state='expected', code_verifier='private-verifier')
        def acquire_token_by_auth_code_flow(self, flow, args):
            if args.get('state') != flow['state']:
                raise ValueError('state mismatch')
            return dict(id_token_claims=self.identity)  # No Graph access token required.
    def factory(config, cache, offline_access):
        assert offline_access is False
        return MSAL()
    monkeypatch.setattr('app.auth.make_msal', factory)
    return MSAL


def start_login(client):
    token = csrf(client)
    assert client.post('/auth/login', data={'csrf_token':token}).status_code == 302


def test_all_private_routes_require_login(app, upload):
    location = upload().json['url']
    anonymous = app.test_client()
    for path in ['/', '/m365/', '/m365/settings', '/admin/', location,
                 *[location + '/files/' + kind for kind in ['audio', 'txt', 'html', 'log']]]:
        response = anonymous.get(path)
        assert response.status_code == 303 and response.location == '/auth/login', path
    for path in ['/api/jobs', location.replace('/jobs/', '/api/jobs/'), '/m365/api/browse']:
        response = anonymous.get(path)
        assert response.status_code == 401 and response.headers['X-Login-Required'] == '1'
        assert location not in response.text
    for path in ['/jobs', location + '/retry', '/m365/api/jobs', '/m365/settings', '/admin/legacy/claim']:
        assert anonymous.post(path, headers={'Accept':'application/json'}).status_code == 401
    assert anonymous.get('/healthz').status_code == 200
    assert anonymous.get('/auth/login').status_code == 200
    assert anonymous.get('/auth/setup').status_code == 200


def test_login_without_configuration_fails_closed(app):
    with app.extensions['sessions'].begin() as db:
        db.execute(delete(IntegrationConfig))
    client = app.test_client()
    assert 'Einrichtung für den Betreiber' in client.get('/auth/login').text
    assert client.get('/api/jobs').status_code == 401
    assert client.post('/m365/settings').location == '/auth/login'
    response = client.post('/auth/login', data={'csrf_token':csrf(client)}, follow_redirects=True)
    assert 'zuerst vom Betreiber' in response.text


def test_login_is_one_use_rotates_session_and_has_no_graph_connection(app, oidc):
    client = app.test_client()
    assert client.post('/auth/login').status_code == 400
    start_login(client)
    old_cookie = client.get_cookie('session').value
    assert 'private-verifier' not in old_cookie
    response = client.get('/auth/callback?state=expected')
    assert response.status_code == 303 and response.location == '/'
    assert client.get_cookie('session').value != old_cookie
    assert client.get('/api/jobs').status_code == 200
    assert client.get('/m365/api/browse').status_code == 401
    with client.session_transaction() as browser:
        assert 0 < browser['auth_until'] - time.time() <= 3600
        assert 'login_flow' not in browser
    with app.extensions['sessions']() as db:
        assert db.scalar(select(func.count()).select_from(M365Connection)) == 0
        assert db.get(User, app.config['TEST_USER'].id).role == 'user'
    assert client.get('/auth/callback?state=expected').location == '/auth/login'
    replay = app.test_client(); replay.set_cookie('session', old_cookie)
    assert replay.get('/api/jobs').status_code == 401


@pytest.mark.parametrize('failure', ['state', 'expired', 'client_changed', 'tenant_changed', 'no_roles', 'blocked'])
def test_invalid_logins_never_authenticate(app, oidc, failure):
    client = app.test_client(); start_login(client)
    if failure == 'expired':
        with client.session_transaction() as browser:
            pending = browser['login_flow']; pending['created'] = time.time() - 601; browser['login_flow'] = pending
    elif failure in ['client_changed', 'tenant_changed', 'blocked']:
        with app.extensions['sessions'].begin() as db:
            if failure == 'blocked':
                db.get(User, app.config['TEST_USER'].id).active = False
            else:
                setattr(db.get(IntegrationConfig, 1), 'client_id' if failure == 'client_changed' else 'tenant_id', str(uuid.uuid4()))
    elif failure == 'no_roles':
        oidc.identity = {**oidc.identity, 'roles':[]}
    assert client.get('/auth/callback?state=' + ('wrong' if failure == 'state' else 'expected')).location == '/auth/login'
    assert client.get('/api/jobs').status_code == 401
    with client.session_transaction() as browser:
        assert 'user_id' not in browser and 'login_flow' not in browser


@pytest.mark.parametrize('change', [
    {'tid':str(uuid.uuid4())}, {'oid':'invalid'}, {'aud':str(uuid.uuid4())},
    {'iss':'https://attacker.invalid'}, {'exp':0}, {'exp':float('nan')}, {'exp':float('inf')},
    {'nbf':time.time()+3600}, {'nbf':float('nan')}, {'roles':['Administrator']}, {'roles':'Audio.Admin'},
])
def test_identity_and_role_validation(app, change):
    config = load_config(app.extensions['settings'], app.extensions['sessions'])
    with pytest.raises(M365Error):
        identity_from_claims({**claims(), **change}, config)


def test_first_login_never_grants_admin_or_claims_legacy(app, oidc):
    with app.extensions['sessions'].begin() as db:
        legacy = Job(filename='Private legacy.wav', extension='.wav', size_bytes=1, duration_seconds=1,
                     language='de', speakers='none', model='small', legacy_unassigned=True)
        db.add(legacy); db.flush(); legacy_id = legacy.id
    oidc.identity = {**claims(), 'oid':str(uuid.uuid4())}
    client = app.test_client(); start_login(client); client.get('/auth/callback?state=expected')
    assert client.get('/api/jobs').json['total'] == 0
    assert client.get('/admin/').status_code == 403
    assert claim_job(app.extensions['sessions']) is None
    with app.extensions['sessions']() as db:
        assert db.get(Job, legacy_id).owner_id is None


def test_admin_role_from_entra_and_identity_survive_email_rename(app, upload, oidc):
    location = upload().json['url']
    oidc.identity = {**claims(), 'roles':['Audio.Admin'], 'name':'Renamed Person',
                     'preferred_username':'renamed@example.test'}
    client = app.test_client(); start_login(client); client.get('/auth/callback?state=expected')
    assert client.get('/admin/').status_code == 200
    assert client.get(location).status_code == 200
    with app.extensions['sessions']() as db:
        users = db.scalars(select(User)).all()
        assert len(users) == 1 and users[0].id == app.config['TEST_USER'].id
        assert users[0].username == 'renamed@example.test' and users[0].role == 'admin'


@pytest.mark.parametrize('role', ['user', 'admin'])
def test_local_upload_and_all_results_are_private_even_from_admin(app, client, upload, audio_bytes, role):
    location = upload('Private.wav', owner_id=str(uuid.uuid4())).json['url']
    sessions = app.extensions['sessions']
    with sessions.begin() as db:
        job = db.scalar(select(Job)); job.status = 'completed'; job.error = 'private diagnostic'; job.attempts = 1
        assert job.owner_id == app.config['TEST_USER'].id
        db.add(Transcript(job_id=job.id, text_content='Private transcript', html_content='<p>Private transcript</p>'))
        directory = job_dir(app.extensions['settings'], job.id) / 'attempts' / '1'
        directory.mkdir(parents=True); (directory/'processing.log').write_text('Private worker log')
    other = sign_in(app.test_client(), new_user(app, role))
    token = csrf(other, '/')
    result = other.get('/api/jobs?q=Private').json
    assert result['total'] == 0 and result['counts'] == {} and result['jobs'] == []
    for path in [location, location.replace('/jobs/', '/api/jobs/'),
                 *[location+'/files/'+kind for kind in ['audio','audio?play=1','txt','html','log']]]:
        response = other.get(path)
        assert response.status_code == 404 and b'Private' not in response.data, path
    assert other.post(location + '/retry', data={'csrf_token':token}).status_code == 404
    for kind in ['audio','txt','html','log']:
        assert client.get(location + '/files/' + kind).status_code == 200
    # Local uploads of the second user remain separate in both directions.
    response = other.post('/jobs', data={'csrf_token':token, 'audio':(io.BytesIO(audio_bytes), 'Second.wav')},
                          headers={'Accept':'application/json'})
    assert response.status_code == 201
    assert client.get(response.json['url']).status_code == 404
    assert client.get('/api/jobs').json['total'] == other.get('/api/jobs').json['total'] == 1


def test_regular_user_cannot_administer_or_change_global_config(app):
    client = sign_in(app.test_client(), new_user(app))
    token = csrf(client, '/')
    assert 'client_secret' not in client.get('/m365/settings').text
    assert client.get('/admin/').status_code == 403
    for path in ['/m365/settings', '/admin/legacy/claim', f"/admin/users/{app.config['TEST_USER'].id}/access"]:
        assert client.post(path, data={'csrf_token':token}).status_code == 403


def test_expiry_logout_and_local_block_revoke_access(app, client, token):
    old_cookie = client.get_cookie('session').value
    assert client.post('/auth/logout', data={'csrf_token':token}).location == '/auth/login'
    replay = app.test_client(); replay.set_cookie('session', old_cookie)
    assert replay.get('/api/jobs').status_code == 401
    assert client.get('/api/jobs').status_code == 401
    sign_in(client, app.config['TEST_USER'])
    with client.session_transaction() as browser:
        browser['auth_until'] = time.time()-1
    assert client.get('/api/jobs').status_code == 401
    sign_in(client, app.config['TEST_USER'])
    with app.extensions['sessions'].begin() as db:
        db.get(User, app.config['TEST_USER'].id).active = False
    assert client.get('/api/jobs').status_code == 401


@pytest.mark.parametrize('rotate', [False, True])
def test_concurrent_response_cannot_resurrect_revoked_session(app, client, rotate):
    cookie = client.get_cookie('session').value
    interface = app.session_interface
    with app.test_request_context('/', headers={'Cookie':'session=' + cookie}):
        stale = interface.open_session(app, request)
    with app.extensions['sessions'].begin() as db:
        db.execute(delete(BrowserSession).where(BrowserSession.id == stale.sid))
    if rotate:
        stale.rotate(); stale.rotate()
    stale['late_response'] = True
    response = Response()
    interface.save_session(app, stale, response)
    assert 'Set-Cookie' not in response.headers
    with app.extensions['sessions']() as db:
        assert db.get(BrowserSession, stale.sid) is None


def test_admin_block_clears_sessions_tokens_and_records_action(app, client, token):
    user = new_user(app)
    other = sign_in(app.test_client(), user)
    with app.extensions['sessions'].begin() as db:
        db.add(M365Connection(owner_id=user.id, tenant_id=TENANT, client_id=CLIENT, object_id=user.object_id,
            display_name='Second', username=user.username, home_account_id='second',
            cache_ciphertext=cipher(app.extensions['settings']).encrypt(b'{}').decode()))
    assert client.post(f'/admin/users/{user.id}/access', data={'csrf_token':token, 'active':'false'}).status_code == 303
    assert other.get('/api/jobs').status_code == 401
    with app.extensions['sessions']() as db:
        assert db.scalar(select(M365Connection)).cache_ciphertext is None
        assert db.scalar(select(AuditEvent)).action == 'access_disabled'
    assert client.post(f"/admin/users/{app.config['TEST_USER'].id}/access", data={'csrf_token':token, 'active':'false'}).status_code == 400
    assert client.post(f'/admin/users/{user.id}/access', data={'csrf_token':token, 'active':'true'}).status_code == 303
    assert other.get('/api/jobs').status_code == 401  # Fresh Entra login required.


def test_legacy_claim_is_explicit_atomic_and_does_not_reassign_owned_jobs(app, client, token, upload):
    upload('Already owned.wav')
    other = new_user(app)
    with app.extensions['sessions'].begin() as db:
        template = dict(extension='.wav', size_bytes=1, duration_seconds=1, language='de', speakers='none', model='small')
        db.add(Job(filename='Other private.wav', owner_id=other.id, **template))
        db.add(Job(filename='Legacy.wav', legacy_unassigned=True, **template))
    assert client.get('/api/jobs').json['total'] == 1
    page = client.get('/admin/').text
    assert '1 Bestandsaufnahmen' in page and 'Other private' not in page and 'Legacy.wav' not in page
    assert client.post('/admin/legacy/claim', data={'csrf_token':token}).status_code == 400
    assert client.post('/admin/legacy/claim', data={'csrf_token':token, 'confirm':'assign-to-me','count':'2'}).status_code == 409
    assert client.post('/admin/legacy/claim', data={'csrf_token':token, 'confirm':'assign-to-me','count':'1'}).status_code == 303
    assert client.get('/api/jobs').json['total'] == 2
    with app.extensions['sessions']() as db:
        assert db.scalar(select(Job).where(Job.filename == 'Other private.wav')).owner_id == other.id
        assert db.scalar(select(AuditEvent)).affected_count == 1


def test_database_rejects_ownerless_new_job_and_cross_owner_connection(app):
    sessions = app.extensions['sessions']
    template = dict(filename='New.wav', extension='.wav', size_bytes=1, duration_seconds=1,
                    language='de', speakers='none', model='small')
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.add(Job(**template)); db.flush()
    other = new_user(app)
    with sessions.begin() as db:
        connection = M365Connection(owner_id=other.id, tenant_id=TENANT, client_id=CLIENT, object_id=other.object_id,
            display_name='Second', username=other.username, home_account_id='second')
        db.add(connection); db.flush(); connection_id = connection.id
    with pytest.raises(IntegrityError), sessions.begin() as db:
        db.add(Job(owner_id=app.config['TEST_USER'].id, connection_id=connection_id, source='onedrive', **template)); db.flush()


def test_operator_configuration_is_encrypted_and_invalidates_old_identity(app, client):
    settings, sessions = app.extensions['settings'], app.extensions['sessions']
    configure(settings, sessions, TENANT, str(uuid.uuid4()), 'new-private-secret')
    assert client.get('/api/jobs').status_code == 401
    with sessions() as db:
        assert 'new-private-secret' not in db.get(IntegrationConfig, 1).secret_ciphertext
    with pytest.raises(ValueError):
        configure(settings, sessions, 'invalid', CLIENT, 'secret')
