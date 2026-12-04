# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import importlib.util
import json
import tarfile
from pathlib import Path

import pytest

from app import source

spec = importlib.util.spec_from_file_location('source_archive', Path(__file__).parents[1] / 'scripts/build_source_archive.py')
archive_builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive_builder)


def project(root):
    for name in ['LICENSE', 'Dockerfile', 'compose.yaml', 'start.sh', 'app/__init__.py',
                 'scripts/build_source_archive.py', 'docs/installation.md', '.env.example']:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('reviewed source')
    return root


def test_source_archive_contains_actual_sources_but_no_operator_files(tmp_path):
    root = project(tmp_path / 'project')
    (root / 'app/__init__.py').write_text('local modification included')
    for name in ['.env', '.git/config', 'data/recordings/private.wav', 'tls/key.pem',
                 'app/.env.local', 'app/__pycache__/code.pyc', 'private/passwords.txt',
                 'branding/company.png', 'notes.txt']:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('must never be offered')
    target = tmp_path / 'source.tar.gz'
    archive_builder.build(root, target)
    with tarfile.open(target) as archive:
        names = archive.getnames()
        assert 'audio-zu-text/.env.example' in names
        data = archive.extractfile('audio-zu-text/app/__init__.py').read()
        assert data == b'local modification included'
        manifest = json.load(archive.extractfile('audio-zu-text/SOURCE_MANIFEST.json'))
        assert manifest['app/__init__.py'] == hashlib.sha256(data).hexdigest()
        assert all(b'must never be offered' not in archive.extractfile(name).read() for name in names)
    second = tmp_path / 'second.tar.gz'
    archive_builder.build(root, second)
    assert target.read_bytes() == second.read_bytes()


def test_source_archive_rejects_links_to_other_files(tmp_path):
    root = project(tmp_path / 'project')
    outside = tmp_path / 'operator-secret'
    outside.write_text('private')
    (root / 'app/linked.py').symlink_to(outside)
    with pytest.raises(ValueError, match='symlinks'):
        archive_builder.build(root, tmp_path / 'archive.tar.gz')


def test_source_download_is_public_and_cannot_select_other_files(app, tmp_path, monkeypatch):
    target = tmp_path / 'source.tar.gz'
    target.write_bytes(b'fixed build archive')
    monkeypatch.setattr(source, 'SOURCE_ARCHIVE', target)
    anonymous = app.test_client()
    response = anonymous.get('/source?path=/etc/passwd')
    assert response.status_code == 200
    assert response.data == b'fixed build archive'
    assert response.mimetype == 'application/gzip'
    assert 'attachment;' in response.headers['Content-Disposition']
    assert '/source' in anonymous.get('/auth/login').text
    assert anonymous.get('/source/../../etc/passwd').status_code != 200
    target.unlink()
    assert anonymous.get('/source').status_code == 503
