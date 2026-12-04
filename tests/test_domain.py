# SPDX-License-Identifier: AGPL-3.0-only
from dataclasses import replace

import pytest

from app import create_app
from app.config import Settings, normalize_origin, validate_domain


@pytest.fixture
def domain_app(app):
    configured = create_app(replace(app.extensions['settings'],
        base_url='https://audio.test:443', trust_proxy=True))
    configured.config['TESTING'] = True
    yield configured
    configured.extensions['db_engine'].dispose()


def test_domain_drives_csp_and_microsoft_callback(domain_app):
    response = domain_app.test_client().get('/auth/setup', base_url='https://audio.test')
    assert response.status_code == 200
    assert 'https://audio.test/m365/callback' in response.text
    policy = response.headers['Content-Security-Policy']
    for directive in ('script-src', 'style-src', 'img-src', 'media-src', 'connect-src', 'font-src'):
        assert f'{directive} https://audio.test;' in policy
    assert "default-src 'none'" in policy
    assert "base-uri 'none'" in policy
    assert "object-src 'none'" in policy
    assert "frame-ancestors 'none'" in policy
    assert 'form-action https://audio.test https://login.microsoftonline.com' in policy
    assert 'localhost' not in policy and '*' not in policy and "'unsafe-inline'" not in policy


@pytest.mark.parametrize('host', ['localhost', '127.0.0.1', 'example.test',
    'other.example.test', 'audio.test.attacker.test'])
def test_only_exact_configured_host_is_accepted(domain_app, host):
    response = domain_app.test_client().get('/', headers={'Host':host,
        'X-Forwarded-Host':'audio.test', 'X-Forwarded-Proto':'https'})
    assert response.status_code == 400


def test_domain_can_be_changed_without_changing_code(app):
    configured = create_app(replace(app.extensions['settings'], base_url='https://audio.example.test:8443'))
    try:
        client = configured.test_client()
        response = client.get('/auth/setup', base_url='https://audio.example.test:8443')
        assert response.status_code == 200
        assert 'https://audio.example.test:8443/m365/callback' in response.text
        assert 'connect-src https://audio.example.test:8443;' in response.headers['Content-Security-Policy']
        assert client.get('/', base_url='https://audio.test').status_code == 400
    finally:
        configured.extensions['db_engine'].dispose()


@pytest.mark.parametrize('domain', ['*.example.test', '.example.test', 'https://example.test',
    'example.test:443', 'example.test;script-src *', 'a..ch', '-invalid.ch'])
def test_domain_rejects_wildcards_paths_and_configuration_injection(domain):
    with pytest.raises(ValueError):
        validate_domain(domain)


@pytest.mark.parametrize('origin', ['https://user:pass@example.test', 'https://example.test/path',
    'https://example.test?x=1', 'https://example.test#x', 'https://example.test:0'])
def test_origin_is_safe_to_use_in_csp(origin):
    with pytest.raises(ValueError):
        normalize_origin(origin)


def test_domain_and_port_environment_define_one_canonical_origin(monkeypatch):
    monkeypatch.setenv('APP_DOMAIN', 'audio.example.test')
    monkeypatch.setenv('PORT', '443')
    assert Settings.from_env().base_url == 'https://audio.example.test'
    monkeypatch.setenv('PORT', '8443')
    assert Settings.from_env().base_url == 'https://audio.example.test:8443'


def test_neutral_default_does_not_override_an_explicit_domain(monkeypatch):
    monkeypatch.setenv('SECRET_KEY', 'synthetic-test-key')
    monkeypatch.setenv('POSTGRES_PASSWORD', 'synthetic-test-password')
    monkeypatch.delenv('APP_DOMAIN', raising=False)
    monkeypatch.setenv('PORT', '443')
    assert Settings.from_env().base_url == 'https://audio.test'
    monkeypatch.setenv('APP_DOMAIN', 'audio.example.com')
    assert Settings.from_env().base_url == 'https://audio.example.com'
