# SPDX-License-Identifier: AGPL-3.0-only
"""The local helper must not send file bytes to a target selected by an untrusted grant."""
import importlib.util
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location('upload_local_audio', Path(__file__).parents[1] / 'scripts/upload_local_audio.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


@pytest.mark.parametrize('target,server', [
    ('https://other.example/mcp-audio-upload', 'https://audio.example'),
    ('https://audio.example:8443/mcp-audio-upload', 'https://audio.example'),
    ('http://audio.example/mcp-audio-upload', 'https://audio.example'),
    ('https://audio.example/mcp-audio-upload?secret=example', 'https://audio.example'),
    ('https://user:password@audio.example/mcp-audio-upload', 'https://audio.example'),
    ('https://audio.example/other', 'https://audio.example'),
    ('https://audio.example/mcp-audio-upload', None),
    ('https://audio.example/mcp-audio-upload', 'http://audio.example'),
    ('https://audio.example/mcp-audio-upload', 'https://audio.example/path'),
])
def test_unexpected_target_never_sends_bytes(tmp_path, monkeypatch, target, server):
    audio = tmp_path / 'synthetic.wav'
    audio.write_bytes(b'synthetic audio bytes')
    args = ['upload_local_audio.py', str(audio), '--upload']
    if server:
        args += ['--server', server]
    monkeypatch.setattr(sys, 'argv', args)
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps({'upload_url': target, 'upload_token': 'synthetic-grant'})))
    monkeypatch.setattr(helper.requests, 'post', lambda *a, **kw: pytest.fail('must not send bytes'))
    with pytest.raises(ValueError):
        helper.main()


def test_explicit_server_upload_preserves_tls_and_blocks_redirects(tmp_path, monkeypatch, capsys):
    audio = tmp_path / 'synthetic.wav'
    audio.write_bytes(b'synthetic audio bytes')
    monkeypatch.setattr(sys, 'argv', ['upload_local_audio.py', str(audio), '--upload', '--server', 'https://audio.example:8443'])
    target = 'https://audio.example:8443/mcp-audio-upload'
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps({'upload_url': target, 'upload_token': 'synthetic-grant'})))
    def post(url, **kwargs):
        assert url == target
        assert kwargs['data'].read() == b'synthetic audio bytes'
        assert kwargs['allow_redirects'] is False
        assert kwargs.get('verify', True) is True
        return SimpleNamespace(status_code=202, json=lambda: {'job': {'id': 'example'}})
    monkeypatch.setattr(helper.requests, 'post', post)
    helper.main()
    assert json.loads(capsys.readouterr().out) == {'job': {'id': 'example'}}
