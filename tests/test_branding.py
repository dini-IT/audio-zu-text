# SPDX-License-Identifier: AGPL-3.0-only
import base64
from dataclasses import replace

import pytest

from app import create_app
from app.branding import Branding, linear, readable_color

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')


def test_neutral_branding_is_public_without_a_logo(app, client):
    anonymous = app.test_client()
    for route in ['/auth/login', '/auth/setup', '/api/']:
        page = anonymous.get(route)
        assert page.status_code == 200
        assert 'Audio-zu-Text' in page.text
        assert '/branding/theme.css' in page.text
        assert '/branding/logo' not in page.text
    dashboard = client.get('/')
    assert dashboard.status_code == 200
    assert 'Audio-zu-Text' in dashboard.text
    assert '/branding/logo' not in dashboard.text
    assert anonymous.get('/branding/logo').status_code == 404
    css = anonymous.get('/branding/theme.css')
    assert css.status_code == 200 and css.mimetype == 'text/css'
    assert '#1f2937' in css.text and '#2563eb' in css.text
    assert "'unsafe-inline'" not in css.headers['Content-Security-Policy']


@pytest.mark.parametrize("color", ["#ffffff", "#000000", "#ffcc00", "#243047", "#315e9b"])
def test_brand_colors_remain_readable_on_both_surfaces(color):
    def luminance(value):
        channels = bytes.fromhex(value[1:])
        return sum(weight * linear(channel / 255)
                   for weight, channel in zip((0.2126, 0.7152, 0.0722), channels))

    light = readable_color(color, dark=False)
    dark = readable_color(color, dark=True)
    assert (luminance("#f5f6f8") + 0.05) / (luminance(light) + 0.05) >= 4.5
    assert (luminance(dark) + 0.05) / (luminance("#1e222b") + 0.05) >= 4.5
    assert color in (light, dark)


def test_operator_branding_applies_to_login_docs_and_spec(app, tmp_path):
    (tmp_path / 'logo.png').write_bytes(PNG)
    brand = Branding(name='Gemeinde & Team', tagline='<b>Eigene Aufnahmen</b>',
                     primary_color='#123456', accent_color='#345678', logo='logo.png', directory=tmp_path)
    branded = create_app(replace(app.extensions['settings'], branding=brand))
    try:
        browser = branded.test_client()
        for route in ['/auth/login', '/api/']:
            page = browser.get(route)
            assert 'Gemeinde &amp; Team' in page.text
            assert '&lt;b&gt;Eigene Aufnahmen&lt;/b&gt;' in page.text
            assert '/branding/logo' in page.text
        assert browser.get('/api/openapi.json').json['info']['title'] == 'Gemeinde & Team API'
        assert '#123456' in browser.get('/branding/theme.css').text
        logo = browser.get('/branding/logo?path=/etc/passwd')
        assert logo.data == PNG and logo.mimetype == 'image/png'
        assert logo.headers['X-Content-Type-Options'] == 'nosniff'
        assert browser.get('/branding/logo.png').status_code != 200
    finally:
        branded.extensions['db_engine'].dispose()


@pytest.mark.parametrize('values', [
    {'name': ''}, {'name': 'x\ny'}, {'name': 'x' * 81},
    {'primary_color': '#fff; background:url(https://example.com)'},
    {'accent_color': 'red'}, {'logo': '../private.png'}, {'logo': '/data/secret.png'},
    {'logo': 'https://example.com/logo.png'}, {'logo': 'logo.svg'},
])
def test_branding_rejects_invalid_configuration(values):
    with pytest.raises(ValueError):
        Branding(**values)


def test_brand_logo_rejects_html_oversize_and_external_symlinks(tmp_path):
    root = tmp_path / 'logos'
    root.mkdir()
    path = root / 'logo.png'
    brand = Branding(logo='logo.png', directory=root)
    path.write_text('<svg onload="alert(1)"></svg>')
    with pytest.raises(ValueError, match='SVG/HTML'):
        brand.load_logo()
    path.write_bytes(PNG + b'x' * (2 * 1024 * 1024))
    with pytest.raises(ValueError, match='2 MiB'):
        brand.load_logo()
    path.unlink()
    (tmp_path / 'private.png').write_bytes(PNG)
    path.symlink_to(tmp_path / 'private.png')
    with pytest.raises(ValueError, match='Branding-Verzeichnis'):
        brand.load_logo()


def test_branding_reads_operator_environment(monkeypatch):
    monkeypatch.setenv('BRAND_NAME', 'Meine Organisation')
    monkeypatch.setenv('BRAND_ACCENT_COLOR', '#123456')
    monkeypatch.setenv('BRAND_LOGO', 'company.webp')
    brand = Branding.from_env()
    assert brand.name == 'Meine Organisation' and brand.accent_color == '#123456'
    assert brand.logo == 'company.webp'
