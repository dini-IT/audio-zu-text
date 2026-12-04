# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import io
import json
import uuid
from dataclasses import replace
from pathlib import Path

import pytest
from werkzeug.datastructures import FileStorage

from app.file_imports import create_import
from app.local_uploads import signer
from app.models import Job
from app.noscribe import command_for
from app.prepare_models import ensure_model
from app.services import JobService, ServiceError, fingerprint
from test_local_uploads import args, post
from test_mcp import credential, http_server, reference, rpc


def test_mcp_schema_default_choices_and_model_in_status(app):
    raw, _ = credential(app)
    with http_server(app) as settings:
        tools = {t['name']: t for t in rpc(settings, raw, 'tools/list').json()['result']['tools']}
        for name in ('transcribe_audio', 'prepare_audio_upload'):
            schema = tools[name]['inputSchema']
            assert schema['properties']['model']['enum'] == ['large-v3-turbo', 'small']
            assert schema['properties']['model']['default'] == 'large-v3-turbo'
            assert 'model' not in schema['required']
        for i, requested in enumerate([None, 'small', 'large-v3-turbo']):
            arguments = dict(file=reference(), idempotency_key=f'model-choice-{i}')
            if requested:
                arguments['model'] = requested
            result = rpc(settings, raw, 'tools/call', {'name': 'transcribe_audio', 'arguments': arguments}).json()['result']
            assert not result.get('isError'), result
            job = result['structuredContent']['job']
            expected = requested or 'large-v3-turbo'
            assert job['model'] == expected
            status = rpc(settings, raw, 'tools/call', {'name': 'get_transcription_status', 'arguments': {'job_id': job['id']}}).json()['result']
            assert status['structuredContent']['job']['model'] == expected
            with app.extensions['sessions']() as db:
                stored = db.get(Job, uuid.UUID(job['id']))
                command = command_for(stored, 'input.wav', 'out.html')
                assert command[command.index('--model') + 1] == expected
        listed = rpc(settings, raw, 'tools/call', {'name': 'list_transcriptions'}).json()['result']
        assert {j['model'] for j in listed['structuredContent']['jobs']} == {'small', 'large-v3-turbo'}
        bad = rpc(settings, raw, 'tools/call', {'name': 'transcribe_audio', 'arguments': {
            'file': reference(), 'idempotency_key': 'bad-model', 'model': '../../other'}}).json()['result']
        assert bad['isError']


@pytest.mark.parametrize('model', [None, 'small', 'large-v3-turbo'])
def test_direct_upload_grant_binds_selected_model(app, audio_bytes, model):
    raw, _ = credential(app)
    arguments = args(audio_bytes)
    if model:
        arguments['model'] = model
    with http_server(app) as settings:
        result = rpc(settings, raw, 'tools/call', {'name': 'prepare_audio_upload', 'arguments': arguments}).json()['result']
        assert not result.get('isError'), result
        ticket = result['structuredContent']
    payload = signer(app.extensions['settings']).loads(ticket['upload_token'])
    expected = model or 'large-v3-turbo'
    assert payload['model'] == expected
    # An untrusted query parameter cannot override the model in the signed grant.
    response = app.test_client().post('/mcp-audio-upload?model=untrusted', data=audio_bytes,
        headers={'X-Audio-Upload-Token': ticket['upload_token']}, content_type='application/octet-stream')
    assert response.status_code == 202, response.text
    assert response.json['job']['model'] == expected
    assert post(app, ticket, audio_bytes).json['job']['id'] == response.json['job']['id']


def test_model_change_conflicts_for_both_import_paths(app, audio_bytes):
    settings, sessions, owner = app.extensions['settings'], app.extensions['sessions'], app.config['TEST_USER'].id
    service = JobService(settings, sessions, owner)
    def upload(model):
        return service.upload(FileStorage(stream=io.BytesIO(audio_bytes), filename='sample.wav'),
                              idempotency_key='same-upload', model=model)
    first = upload('small')
    assert upload('small').id == first.id
    with pytest.raises(ServiceError) as exc:
        upload('large-v3-turbo')
    assert exc.value.code == 'idempotency_conflict'
    initial = create_import(settings, sessions, owner, reference(), 'de', 'none', 'same-import', model='small')
    assert create_import(settings, sessions, owner, reference(), 'de', 'none', 'same-import', model='small').id == initial.id
    with pytest.raises(ServiceError) as exc:
        create_import(settings, sessions, owner, reference(), 'de', 'none', 'same-import', model='large-v3-turbo')
    assert exc.value.code == 'idempotency_conflict'
    assert service.get(first.id).model == service.get(initial.id).model == 'small'


def test_existing_small_upload_and_legacy_grant_survive_default_change(app, audio_bytes):
    from app.local_uploads import prepare
    settings, sessions, owner = app.extensions['settings'], app.extensions['sessions'], app.config['TEST_USER'].id
    old_service = JobService(replace(settings, model='small'), sessions, owner)
    arguments = args(audio_bytes)
    ticket = prepare(old_service, **arguments)
    payload = signer(settings).loads(ticket['upload_token'])
    del payload['model']
    ticket['upload_token'] = signer(settings).dumps(payload)
    first = post(app, ticket, audio_bytes)
    assert first.status_code == 202 and first.json['job']['model'] == 'small'
    # Emulate an already persisted upload fingerprint from before this change.
    with sessions.begin() as db:
        job = db.get(Job, uuid.UUID(first.json['job']['id']))
        job.request_fingerprint = fingerprint([hashlib.sha256(audio_bytes).hexdigest(),
            arguments['filename'], arguments['language'], arguments['speakers'], None])
    assert post(app, ticket, audio_bytes).json['job']['id'] == first.json['job']['id']
    new_ticket = prepare(JobService(settings, sessions, owner), **arguments)
    assert post(app, new_ticket, audio_bytes).status_code == 409


def test_legacy_remote_import_retry_requires_same_model(app):
    settings, sessions, owner = app.extensions['settings'], app.extensions['sessions'], app.config['TEST_USER'].id
    job = create_import(settings, sessions, owner, reference(), 'auto', 'none', 'old-import', model='small')
    with sessions.begin() as db:
        db.get(Job, job.id).request_fingerprint = fingerprint([reference(), 'auto', 'none'])
    assert create_import(settings, sessions, owner, reference(), 'auto', 'none', 'old-import', model='small').id == job.id
    with pytest.raises(ServiceError) as exc:
        create_import(settings, sessions, owner, reference(), 'auto', 'none', 'old-import', model='large-v3-turbo')
    assert exc.value.code == 'idempotency_conflict'


@pytest.mark.parametrize('vocabulary', ['vocabulary.txt', 'vocabulary.json'])
def test_model_cache_reuses_both_vocabulary_formats(tmp_path, vocabulary):
    dest = tmp_path / 'model'
    calls = []
    def download(**kwargs):
        calls.append(kwargs)
        dest.mkdir(exist_ok=True)
        for filename in ['model.bin', 'config.json', 'tokenizer.json', vocabulary]:
            (dest / filename).write_text('test')
    ensure_model(dest, 'test/model', download)
    ensure_model(dest, 'test/model', download)
    assert len(calls) == 1
    (dest / 'model.bin').unlink()
    ensure_model(dest, 'test/model', download)
    assert len(calls) == 2


def test_incomplete_model_is_not_marked_ready(tmp_path):
    dest = tmp_path / 'incomplete'
    with pytest.raises(RuntimeError, match='unvollständig'):
        ensure_model(dest, 'test/model', lambda **kwargs: dest.mkdir())
    assert not (dest / '.download-complete.json').exists()


def test_model_preparation_pins_revision_and_preserves_notices(tmp_path):
    from app.transcription_models import MODEL_REVISIONS
    repository = 'Systran/faster-whisper-small'
    dest = tmp_path / 'small'
    dest.mkdir()
    for name in ['model.bin', 'config.json', 'tokenizer.json', 'vocabulary.txt']:
        (dest / name).write_text('existing model')
    # An older cache has no reviewed revision or downloaded model card.
    (dest / '.download-complete.json').write_text(json.dumps({'repository': repository}))
    calls = []
    ensure_model(dest, repository, lambda **kwargs: calls.append(kwargs))
    assert calls[0]['revision'] == MODEL_REVISIONS[repository]
    assert {'README*', 'LICENSE*', 'NOTICE*'}.issubset(calls[0]['allow_patterns'])
    assert 'OpenAI' in (dest / 'LICENSE-whisper.txt').read_text()
    ensure_model(dest, repository, lambda **kwargs: pytest.fail('valid cache downloaded again'))
