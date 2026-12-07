# SPDX-License-Identifier: AGPL-3.0-only
"""File-bound upload grants issued only through an authenticated MCP write tool."""
import hashlib
import hmac
import tempfile
import uuid

from flask import Blueprint, jsonify, request
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.datastructures import FileStorage

from .auth import dependencies
from .m365_auth import load_config
from .services import JobService, ServiceError, options, request_identity, require_active_owner, selected_model

bp = Blueprint('local_uploads', __name__)
LIFETIME = 600


def signer(settings):
    return URLSafeTimedSerializer(settings.secret_key, salt='mcp-local-audio-upload-v2')


def prepare(service, filename, size_bytes, sha256, idempotency_key, language, speakers, model=None):
    filename, _ = options(filename, language, speakers)
    model = selected_model(service.settings, model)
    request_identity(service.owner_id, idempotency_key, 'upload')
    if size_bytes < 1 or size_bytes > service.settings.max_upload_mb * 1024 * 1024:
        raise ServiceError('Die Datei ist zu gross oder leer.', 413, 'upload_too_large')
    config = load_config(service.settings, service.sessions)
    with service.sessions.begin() as db:
        owner = require_active_owner(db, service.owner_id)
        if not owner.entra or owner.entra.tenant_id != config.tenant_id:
            raise ServiceError('Der Benutzer ist nicht freigegeben.', 403, 'access_denied')
    grant = signer(service.settings).dumps(dict(owner=str(service.owner_id), tenant=config.tenant_id, epoch=owner.access_epoch,
        client=config.client_id, filename=filename, size=size_bytes, sha256=sha256,
        key=idempotency_key, language=language, speakers=speakers, model=model))
    return dict(upload_url=service.settings.base_url + '/mcp-audio-upload',
        upload_token=grant, expires_in_seconds=LIFETIME, method='POST',
        content_type='application/octet-stream')


@bp.post('/mcp-audio-upload')
def upload():
    settings, sessions = dependencies()
    raw = request.headers.get('X-Audio-Upload-Token', '')
    try:
        if not raw or len(raw) > 8192:
            raise ValueError()
        grant = signer(settings).loads(raw, max_age=LIFETIME)
        owner_id = uuid.UUID(grant['owner'])
    except (BadData, ValueError, KeyError, TypeError):
        raise ServiceError('Die Upload-Freigabe ist ungültig oder abgelaufen.', 401, 'invalid_upload_grant') from None
    config = load_config(settings, sessions)
    if (grant['tenant'], grant['client']) != (config.tenant_id, config.client_id):
        raise ServiceError('Die Upload-Freigabe ist nicht mehr gültig.', 401, 'invalid_upload_grant')
    with sessions.begin() as db:
        owner = require_active_owner(db, owner_id)
        if grant.get('epoch') != owner.access_epoch:
            raise ServiceError('Die Upload-Freigabe ist abgelaufen.', 401, 'invalid_upload_grant')
        if not owner.entra or owner.entra.tenant_id != config.tenant_id:
            raise ServiceError('Der Benutzer ist nicht freigegeben.', 403, 'access_denied')
    if request.mimetype != 'application/octet-stream':
        raise ServiceError('Die Audiodatei als unveränderte Binärdaten senden.', 415)
    if request.content_length is not None and request.content_length != grant['size']:
        raise ServiceError('Die Dateigrösse stimmt nicht mit der Freigabe überein.', 400, 'file_mismatch')
    with tempfile.TemporaryFile() as stream:
        size, digest = 0, hashlib.sha256()
        while chunk := request.stream.read(min(1024 * 1024, grant['size'] - size + 1)):
            size += len(chunk)
            if size > min(grant['size'], settings.max_upload_mb * 1024 * 1024):
                raise ServiceError('Die Datei überschreitet die freigegebene Grösse.', 413, 'upload_too_large')
            digest.update(chunk)
            stream.write(chunk)
        if size != grant['size'] or not hmac.compare_digest(digest.hexdigest(), grant['sha256']):
            raise ServiceError('Die Datei stimmt nicht mit der Upload-Freigabe überein.', 400, 'file_mismatch')
        stream.seek(0)
        service = JobService(settings, sessions, owner_id)
        job = service.upload(FileStorage(stream=stream, filename=grant['filename']),
            grant['language'], grant['speakers'], idempotency_key=grant['key'], source='mcp',
            model=grant.get('model', 'small'), grant_epoch=grant['epoch'])
    response = jsonify(job=service.serialize(job))
    response.status_code = 202
    response.headers['Cache-Control'] = 'no-store'
    return response
