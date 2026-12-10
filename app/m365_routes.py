# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import json
import time
import uuid
from urllib.parse import quote

import msal
import requests
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .graph import GraphClient, audio_metadata, identifier, safe_cloud_url
from .accounts import invalidate_entra_configuration, tenant_accounts
from .auth import current_user, identity_from_claims, require_admin
from .m365_auth import M365Error, SCOPES, access_token, cipher, load_config, make_msal
from .models import IntegrationConfig, Job, M365Connection, User, utcnow
from .services import require_active_owner
from .storage import ALLOWED_EXTENSIONS

bp = Blueprint('m365', __name__, url_prefix='/m365')


def dependencies():
    return current_app.extensions['settings'], current_app.extensions['sessions']


def current_connection():
    settings, sessions = dependencies()
    user = current_user()
    if not user or not user.entra:
        return None
    try:
        config = load_config(settings, sessions)
    except M365Error:
        return None
    with sessions() as db:
        return db.scalar(select(M365Connection).where(
            M365Connection.owner_id == user.id, M365Connection.tenant_id == user.entra.tenant_id,
            M365Connection.object_id == user.entra.object_id, M365Connection.client_id == config.client_id,
            M365Connection.cache_ciphertext.is_not(None)))


def require_connection():
    connection = current_connection()
    if not connection:
        raise M365Error('Bitte verbinde zuerst dein Microsoft-Konto.', 401)
    return connection


def signer():
    return URLSafeTimedSerializer(current_app.secret_key, salt='m365-selections-v1')


def read_signed(value, kind, connection, age=3600):
    try:
        data = signer().loads(value, max_age=age)
        if data['kind'] != kind or data['account'] != str(connection.id):
            raise ValueError()
        return data
    except (BadSignature, ValueError, KeyError, TypeError):
        raise M365Error('Diese Auswahl ist abgelaufen. Bitte lade die Dateiliste neu.') from None


@bp.errorhandler(M365Error)
def integration_error(exc):
    if request.path.startswith('/m365/api/'):
        return jsonify(error=str(exc)), exc.status
    flash(str(exc), 'error')
    return redirect(url_for('m365.settings_page'), code=303)


@bp.route('/settings', methods=['GET', 'POST'])
def settings_page():
    settings, sessions = dependencies()
    config, problem = None, None
    try:
        config = load_config(settings, sessions)
    except M365Error as exc:
        problem = str(exc)
    if request.method == 'POST':
        require_admin()
        try:
            tenant = str(uuid.UUID(request.form.get('tenant_id', '').strip()))
            client = str(uuid.UUID(request.form.get('client_id', '').strip()))
        except ValueError:
            raise M365Error('Mandanten-ID und Anwendungs-ID müssen gültige UUIDs sein.') from None
        secret = request.form.get('client_secret', '').strip()
        if not secret and config and config.tenant_id == tenant and config.client_id == client:
            secret = config.secret
        if not secret or len(secret) > 4096:
            raise M365Error('Bitte trage den Wert des geheimen Clientschlüssels ein.')
        encrypted = cipher(settings).encrypt(secret.encode()).decode()
        with sessions.begin() as db:
            db.merge(IntegrationConfig(id=1, tenant_id=tenant, client_id=client, secret_ciphertext=encrypted))
            changed = not config or config.tenant_id != tenant or config.client_id != client
            if changed:
                invalidate_entra_configuration(db)
        if changed:
            session.clear()
        session.pop('graph_flow', None)
        session.rotate()
        flash('Entra-Einstellungen gespeichert.' + (' Bitte melde dich erneut an.' if changed else ''), 'success')
        return redirect(url_for('auth.login' if changed else 'm365.settings_page'), code=303)
    return render_template('m365_settings.html', config=config, problem=problem,
                           redirect_uri=settings.base_url + '/m365/callback', connection=current_connection())


@bp.post('/connect')
def connect():
    settings, sessions = dependencies()
    config = load_config(settings, sessions)
    client = make_msal(config, msal.SerializableTokenCache())
    try:
        flow = client.initiate_auth_code_flow(SCOPES, redirect_uri=config.redirect_uri,
                                             prompt='select_account', response_mode='query')
    except (ValueError, requests.RequestException):
        raise M365Error('Die Microsoft-Anmeldung konnte nicht gestartet werden. Bitte prüfe die Einrichtung.', 503) from None
    if not flow.get('auth_uri'):
        raise M365Error('Microsoft hat keine Anmeldeadresse geliefert.', 502)
    session['graph_flow'] = dict(flow=flow, created=time.time(), tenant=config.tenant_id,
                                 client=config.client_id, user_id=str(current_user().id))
    return redirect(flow['auth_uri'])


@bp.get('/callback')
def callback():
    settings, sessions = dependencies()
    pending = session.pop('graph_flow', None)
    config = load_config(settings, sessions)
    if (not pending or time.time() - pending['created'] > 600 or pending['tenant'] != config.tenant_id
            or pending['client'] != config.client_id or pending.get('user_id') != str(current_user().id)):
        raise M365Error('Die Anmeldung ist abgelaufen. Bitte starte sie erneut.')
    cache = msal.SerializableTokenCache()
    client = make_msal(config, cache)
    try:
        result = client.acquire_token_by_auth_code_flow(pending['flow'], dict(request.args))
    except (ValueError, requests.RequestException):
        raise M365Error('Die Anmeldung konnte nicht bestätigt werden. Bitte starte sie erneut.') from None
    claims = result.get('id_token_claims', {})
    if not result.get('access_token'):
        raise M365Error('Microsoft hat die Anmeldung nicht freigegeben. Prüfe Konto und Leseberechtigungen.', 401)
    tenant, object_id, _, _ = identity_from_claims(claims, config, require_role=False)
    if (tenant, object_id) != (current_user().entra.tenant_id, current_user().entra.object_id):
        raise M365Error('Bitte verwende dasselbe Microsoft-Konto wie bei deiner Anmeldung in der Anwendung.', 403)
    account = next((a for a in client.get_accounts() if a.get('local_account_id') == object_id
                    and a.get('realm') == config.tenant_id), None)
    if not account:
        raise M365Error('Das Microsoft-Konto konnte nicht gespeichert werden.', 401)
    values = dict(id=uuid.uuid4(), owner_id=current_user().id, tenant_id=config.tenant_id, client_id=config.client_id, object_id=object_id,
                  display_name=claims.get('name', account.get('username', 'Microsoft-Konto'))[:255],
                  username=account.get('username', '')[:255], home_account_id=account['home_account_id'],
                  cache_ciphertext=cipher(settings).encrypt(cache.serialize().encode()).decode(), connected_at=utcnow())
    with sessions.begin() as db:
        owner = db.scalar(tenant_accounts(tenant).where(User.id == current_user().id, User.available).with_for_update(of=User))
        if not owner or not owner.available or (owner.access_reset_at and pending['created'] <= owner.access_reset_at.timestamp()):
            raise M365Error('Diese Freigabe ist abgelaufen.', 403)
        stmt = insert(M365Connection).values(**values)
        saved = db.scalar(stmt.on_conflict_do_update(constraint='uq_m365_account',
            set_={k: v for k, v in values.items() if k not in ('id', 'owner_id', 'tenant_id', 'object_id', 'client_id')},
            where=M365Connection.owner_id == owner.id).returning(M365Connection.id))
        if saved is None:
            conflict = db.scalar(update(M365Connection).where(M365Connection.tenant_id == tenant,
                M365Connection.object_id == object_id, M365Connection.client_id == config.client_id)
                .values(cache_ciphertext=None).returning(M365Connection.id))
            current_app.logger.warning('Eigentümerkonflikt bei Microsoft-Dateiverbindung %s', conflict)
    if saved is None:
        raise M365Error('Die Dateiverbindung ist gesperrt. Bitte die Zuordnung durch den Betreiber prüfen lassen.', 409)
    session.rotate()
    flash('Dein Microsoft-Konto ist verbunden.', 'success')
    return redirect(url_for('m365.browser'), code=303)


@bp.post('/disconnect')
def disconnect():
    connection = current_connection()
    if connection:
        _, sessions = dependencies()
        with sessions.begin() as db:
            record = db.scalar(select(M365Connection).where(M365Connection.id == connection.id).with_for_update())
            record.cache_ciphertext = None
    session.pop('graph_flow', None)
    session.rotate()
    flash('Microsoft-Verbindung getrennt. Deine gespeicherten Aufnahmen und Transkripte bleiben verfügbar.', 'success')
    return redirect(url_for('m365.settings_page'), code=303)


@bp.get('')
@bp.get('/')
def browser():
    return render_template('m365.html', connection=current_connection())


@bp.get('/api/browse')
def browse():
    settings, sessions = dependencies()
    connection = require_connection()
    source = request.args.get('source', 'onedrive')
    site = request.args.get('site', '')
    drive = request.args.get('drive', '')
    folder = request.args.get('folder', '')
    query = request.args.get('q', '').strip()[:200]
    if source not in ('onedrive', 'sharepoint'):
        raise M365Error('Ungültige Quelle.')
    context = json.dumps([source, site, drive, folder, query])
    with GraphClient(access_token(settings, sessions, connection.id)) as graph:
        if source == 'sharepoint' and not site and not drive:
            kind, path = 'sites', '/sites?search=' + quote(query or '*', safe='')
        elif source == 'sharepoint' and not drive:
            kind, path = 'drives', f'/sites/{identifier(site)}/drives'
        else:
            kind = 'files'
            if source == 'onedrive':
                own_drive = graph.get('/me/drive')['id']
                if drive and drive != own_drive:
                    raise M365Error('Diese Auswahl gehört nicht zu deinem OneDrive.')
                drive = own_drive
            else:
                if graph.get('/drives/' + identifier(drive)).get('driveType') != 'documentLibrary':
                    raise M365Error('Bitte wähle eine SharePoint-Dokumentbibliothek aus.')
            root = f'/drives/{identifier(drive)}' + (f'/items/{identifier(folder)}' if folder else '/root')
            path = root + ("/search(q='" + quote(query.replace("'", "''"), safe='') + "')" if query else '/children')
        cursor = request.args.get('cursor')
        if cursor:
            saved = read_signed(cursor, 'page', connection, age=900)
            if saved['context'] != context:
                raise M365Error('Diese Seite gehört zu einer anderen Suche.')
            path = saved['path']
        result = graph.get(path)
    items = []
    for item in result.get('value', []):
        if kind != 'files':
            items.append(dict(id=item['id'], name=item.get('displayName') or item.get('name', ''), kind=kind))
        elif 'folder' in item:
            items.append(dict(id=item['id'], name=item.get('name', ''), kind='folder'))
        elif 'file' in item and any(item.get('name', '').lower().endswith(ext) for ext in ALLOWED_EXTENSIONS):
            try:
                name, _, size = audio_metadata(item, settings.max_upload_mb * 1024 * 1024)
            except M365Error:
                continue
            selection = signer().dumps(dict(kind='file', account=str(connection.id), source=source,
                                            drive=drive, item=item['id'], version=item['eTag']))
            items.append(dict(id=item['id'], name=name, size=size, kind='audio', selection=selection))
    next_page = None
    if result.get('@odata.nextLink'):
        next_page = signer().dumps(dict(kind='page', account=str(connection.id), context=context,
                                       path=result['@odata.nextLink']))
    return jsonify(items=items, kind=kind, next=next_page)


@bp.post('/api/jobs')
def enqueue():
    from . import LANGUAGES, SPEAKERS
    settings, sessions = dependencies()
    connection = require_connection()
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        raise M365Error('Ungültiger Auftrag.')
    selections = body.get('selections', [])
    language, speakers = body.get('language', 'auto'), body.get('speakers', 'none')
    if not isinstance(selections, list) or not 1 <= len(selections) <= 20:
        raise M365Error('Bitte wähle zwischen 1 und 20 Audiodateien aus.')
    if language not in LANGUAGES or speakers not in SPEAKERS:
        raise M365Error('Ungültige Sprache oder Sprecheroption.')
    jobs = []
    with GraphClient(access_token(settings, sessions, connection.id)) as graph:
        for selection in selections:
            data = read_signed(selection, 'file', connection)
            item = graph.item(data['drive'], data['item'])
            name, extension, size = audio_metadata(item, settings.max_upload_mb * 1024 * 1024)
            if item['eTag'] != data['version']:
                raise M365Error('Eine ausgewählte Datei wurde geändert. Bitte lade die Liste neu.', 409)
            key = hashlib.sha256(json.dumps([str(connection.id), data['drive'], data['item'], data['version'],
                                            language, speakers, settings.model]).encode()).hexdigest()
            jobs.append(dict(id=uuid.uuid4(), owner_id=current_user().id, filename=name[:255], extension=extension, size_bytes=size,
                duration_seconds=0, language=language, speakers=speakers, model=settings.model,
                source=data['source'], connection_id=connection.id, drive_id=data['drive'], item_id=data['item'],
                source_version=data['version'], source_url=item.get('webUrl') if safe_cloud_url(item.get('webUrl')) else None,
                source_path=item.get('parentReference', {}).get('path'), request_key=key))
    results = []
    with sessions.begin() as db:
        owner = require_active_owner(db, current_user().id)
        for values in jobs:
            owner.first_visit = False
            inserted = db.scalar(insert(Job).values(**values).on_conflict_do_nothing(
                index_elements=[Job.request_key]).returning(Job.id))
            job_id = inserted or db.scalar(select(Job.id).where(Job.request_key == values['request_key']))
            results.append(dict(id=str(job_id), existing=inserted is None, url=url_for('detail', job_id=job_id)))
    return jsonify(jobs=results), 201
