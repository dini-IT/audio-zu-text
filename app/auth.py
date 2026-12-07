# SPDX-License-Identifier: AGPL-3.0-only
"""Application sign-in is independent of delegated Microsoft Graph consent."""
import math
import time
import uuid

import msal
import requests
from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import select
from werkzeug.exceptions import SecurityError

from .accounts import LOGIN_FLOW_SECONDS, apply_entra_login, tenant_accounts
from .m365_auth import M365Error, load_config, make_msal
from .models import InstallationAuth, Job, LocalCredential, User

bp = Blueprint('auth', __name__, url_prefix='/auth')
USER_ROLE = 'Audio.User'
ADMIN_ROLE = 'Audio.Admin'
AUTH_LIFETIME = 3600


def dependencies():
    return current_app.extensions['settings'], current_app.extensions['sessions']


def current_user():
    return getattr(g, 'user', None)


def visibility():
    user = current_user()
    return Job.owner_id == user.id if user else Job.id.is_(None)


def require_admin():
    user = current_user()
    if not user or user.role != 'admin':
        abort(403, description='Für diese Aktion sind Administratorrechte erforderlich.')
    return user


def resolve_user():
    settings, sessions = dependencies()
    if not session.get('user_id'):
        return None
    try:
        identity = uuid.UUID(session['user_id'])
        if float(session.get('auth_until', 0)) <= time.time():
            return None
        if settings.auth_mode == "local":
            if session.get("auth_method") != "local":
                return None
            with sessions() as db:
                user = db.scalar(select(User).join(LocalCredential, LocalCredential.user_id == User.id).where(
                    User.id == identity, User.active.is_(True), LocalCredential.initial_until.is_(None),
                    LocalCredential.recovery_hashes.is_not(None)))
                return user if user and session.get("access_epoch") == user.access_epoch else None
        config = load_config(settings, sessions)
        if session.get('auth_client') != config.client_id or session.get('auth_tenant') != config.tenant_id:
            return None
    except (ValueError, TypeError, M365Error):
        return None
    with sessions() as db:
        user = db.scalar(tenant_accounts(config.tenant_id).where(User.id == identity, User.available))
        if user and session.get('access_epoch', '') == user.access_epoch:
            return user
    return None


def install_guard(app):
    @app.before_request
    def authenticate():
        if isinstance(request.routing_exception, SecurityError):
            return None
        settings, sessions = dependencies()
        local = settings.auth_mode == "local"
        if request.endpoint not in {"static", "health"}:
            with sessions() as db:
                if db.scalar(select(InstallationAuth.mode).where(InstallationAuth.id == 1)) != settings.auth_mode:
                    abort(503, description="Anmeldeart und Datenbank passen nicht zusammen.")
        if local and (request.blueprint in {"m365", "mcp_settings", "local_uploads"}
                      or request.endpoint in {"auth.callback", "auth.setup_help", "admin.claim_legacy"}):
            abort(404)
        if request.blueprint == "local_auth" and not local:
            abort(404)
        if request.path == '/api/v1' or request.path.startswith('/api/v1/'):
            from .api_tokens import resolve_api_user
            g.user = resolve_api_user()
            if not g.user:
                response = jsonify(error='Ein gültiger persönlicher Bearer-Token ist erforderlich.')
                response.status_code = 401
                response.headers['WWW-Authenticate'] = 'Bearer realm="audio-zu-text"'
                return response
            return None
        g.user = resolve_user()
        if session.get('user_id') and not g.user:
            session.clear()
            session.rotate()
        public = {'static', 'health', 'auth.login', 'auth.callback', 'auth.setup_help',
                  'api_docs.index', 'api_docs.specification', 'local_uploads.upload', 'source.download',
                  'branding.logo', 'branding.theme', 'local_auth.setup', 'local_auth.recover'}
        if request.endpoint in public or g.user:
            return None
        if request.path.startswith(('/api/', '/m365/api/')) or request.accept_mimetypes.best == 'application/json':
            response = jsonify(error='Bitte melde dich an.' if local else 'Bitte melde dich mit deinem Entra-Konto an.', login_url=url_for('auth.login'))
            response.status_code = 401
            response.headers['X-Login-Required'] = '1'
            return response
        return redirect(url_for('auth.login'), code=303)


def identity_from_claims(claims, config, require_role=True):
    """Enforce app identity and roles after MSAL's authorization-code redemption."""
    try:
        tenant = str(uuid.UUID(claims.get('tid', '')))
        object_id = str(uuid.UUID(claims.get('oid', '')))
        expiry = float(claims['exp'])
        not_before = float(claims.get('nbf', 0))
        if (tenant != config.tenant_id or claims.get('aud') != config.client_id
                or claims.get('iss') != f'https://login.microsoftonline.com/{tenant}/v2.0'
                or not math.isfinite(expiry) or not math.isfinite(not_before)
                or expiry <= time.time() or not_before > time.time() + 60):
            raise ValueError()
    except (ValueError, KeyError, TypeError, AttributeError):
        raise M365Error('Die Microsoft-Identität konnte für diese Anwendung nicht bestätigt werden.', 401) from None
    roles = claims.get('roles', [])
    if not isinstance(roles, list) or not all(isinstance(value, str) for value in roles):
        raise M365Error('Die Rollenangabe von Microsoft ist ungültig.', 401)
    role = 'admin' if ADMIN_ROLE in roles else 'user' if USER_ROLE in roles else None
    if require_role and not role:
        raise M365Error('Dein Konto ist für diese Anwendung nicht freigegeben. Bitte lass dir in Entra die App-Rolle Audio.User oder Audio.Admin zuweisen.', 403)
    return tenant, object_id, role, min(expiry, time.time() + AUTH_LIFETIME)


@bp.errorhandler(M365Error)
def auth_error(exc):
    flash(str(exc), 'error')
    return redirect(url_for('auth.login'), code=303)


@bp.route('/login', methods=['GET', 'POST'])
def login():
    settings, sessions = dependencies()
    if settings.auth_mode == "local":
        from .local_auth import login as local_login
        return local_login()
    config, problem = None, None
    try:
        config = load_config(settings, sessions)
    except M365Error as exc:
        problem = str(exc)
    if request.method == 'GET':
        if current_user():
            return redirect(url_for('index'))
        return render_template('login.html', configured=config is not None, problem=problem)
    if not config:
        raise M365Error('Die Entra-Anmeldung muss zuerst vom Betreiber eingerichtet werden.', 503)
    started_at = time.time()
    # Empty resource scopes + MSAL's built-in openid/profile = login without Graph permissions.
    client = make_msal(config, msal.SerializableTokenCache(), offline_access=False)
    try:
        flow = client.initiate_auth_code_flow([], redirect_uri=settings.base_url + '/auth/callback',
                                             prompt='select_account', response_mode='query')
    except (ValueError, requests.RequestException):
        raise M365Error('Die Entra-Anmeldung konnte nicht gestartet werden. Bitte versuche es erneut.', 503) from None
    if not flow.get('auth_uri'):
        raise M365Error('Microsoft hat keine Anmeldeadresse geliefert.', 502)
    session.clear()
    session.rotate()
    session['login_flow'] = dict(flow=flow, created=started_at, tenant=config.tenant_id, client=config.client_id)
    return redirect(flow['auth_uri'])


@bp.get('/callback')
def callback():
    settings, sessions = dependencies()
    pending = session.pop('login_flow', None)
    config = load_config(settings, sessions)
    if (not pending or time.time() - pending['created'] > LOGIN_FLOW_SECONDS or pending['tenant'] != config.tenant_id
            or pending['client'] != config.client_id):
        raise M365Error('Die Anmeldung ist abgelaufen. Bitte starte sie erneut.')
    client = make_msal(config, msal.SerializableTokenCache(), offline_access=False)
    try:
        result = client.acquire_token_by_auth_code_flow(pending['flow'], dict(request.args))
    except (ValueError, requests.RequestException):
        raise M365Error('Die Anmeldung konnte nicht bestätigt werden. Bitte starte sie erneut.') from None
    claims = result.get('id_token_claims', {})
    if result.get('error'):
        raise M365Error('Die Microsoft-Anmeldung wurde nicht bestätigt.', 401)
    tenant, object_id, role, expiry = identity_from_claims(claims, config, require_role=False)
    with sessions.begin() as db:
        user = apply_entra_login(db, tenant, object_id, role, pending['created'], claims)
        if user:
            user_id = str(user.id)
            epoch = user.access_epoch
    if not user:
        raise M365Error('Die Anmeldung ist nicht freigegeben. Bitte prüfe deine App-Rolle und kontaktiere bei Bedarf die Administration.', 403)
    session.clear()
    session.rotate()
    session.update(user_id=user_id, auth_tenant=tenant, auth_client=config.client_id, auth_until=expiry, access_epoch=epoch)
    return redirect(url_for('index'), code=303)


@bp.post('/logout')
def logout():
    session.clear()
    session.rotate()
    flash('Du bist von dieser Anwendung abgemeldet.', 'success')
    return redirect(url_for('auth.login'), code=303)


@bp.get('/setup')
def setup_help():
    settings, _ = dependencies()
    return render_template('auth_setup.html', base_url=settings.base_url)
