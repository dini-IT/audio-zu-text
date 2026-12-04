# SPDX-License-Identifier: AGPL-3.0-only
import io
import re
from dataclasses import replace

import pytest

from app import create_app
from conftest import sign_in


@pytest.fixture
def https_client(app):
    application = create_app(replace(app.extensions['settings'], base_url='https://localhost:5050', trust_proxy=True))
    application.config['TESTING'] = True
    yield sign_in(application.test_client(), app.config['TEST_USER'], 'https://localhost:5050')
    application.extensions['db_engine'].dispose()


def test_proxy_https_sets_secure_cookie_and_correct_oauth_uri(https_client):
    response = https_client.get('/auth/setup', base_url='http://localhost:5050',
                                headers={'X-Forwarded-Proto':'https', 'X-Forwarded-Host':'attacker.invalid'})
    assert response.status_code == 200
    assert 'https://localhost:5050/m365/callback' in response.text
    assert 'Secure;' in response.headers['Set-Cookie']
    assert 'HttpOnly;' in response.headers['Set-Cookie']
    assert 'SameSite=Lax' in response.headers['Set-Cookie']


def test_https_upload_preserves_csrf_referrer_check(https_client, audio_bytes):
    base = 'http://localhost:5050'
    page = https_client.get('/', base_url=base, headers={'X-Forwarded-Proto':'https'})
    token = re.search(r'name="csrf-token" content="([^"]+)"', page.text).group(1)
    def upload(referrer):
        return https_client.post('/jobs', base_url=base,
            headers={'X-Forwarded-Proto':'https', 'Referer':referrer, 'Accept':'application/json'},
            data={'csrf_token':token, 'audio':(io.BytesIO(audio_bytes), 'HTTPS.wav')})
    assert upload('https://attacker.invalid/').status_code == 400
    assert upload('https://localhost:5050/').status_code == 201


def test_proxy_does_not_trust_forwarded_host(https_client):
    response = https_client.get('/', headers={'Host':'attacker.invalid',
        'X-Forwarded-Host':'localhost', 'X-Forwarded-Proto':'https'})
    assert response.status_code == 400
