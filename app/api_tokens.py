# SPDX-License-Identifier: AGPL-3.0-only
"""Personal bearer credentials; only hashes are stored, never the token itself."""
import hashlib
import re
import secrets
from datetime import timedelta

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from sqlalchemy import func, select

from .auth import current_user, dependencies
from .m365_auth import M365Error, load_config
from .models import ApiToken, User, utcnow

bp = Blueprint("api_keys", __name__, url_prefix="/settings/api")


def token_digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def issue_token(settings, sessions, user, name, days=90):
    if not name or len(name) > 120 or not isinstance(days, int) or not 1 <= days <= 365:
        abort(400, description="Name und Gültigkeit (1–365 Tage) angeben.")
    config = load_config(settings, sessions)
    raw = "dit_" + secrets.token_urlsafe(32)
    with sessions.begin() as db:
        owner = db.scalar(select(User).where(User.id == user.id).with_for_update())
        if not owner or not owner.active or owner.tenant_id != config.tenant_id:
            abort(403)
        count = db.scalar(select(func.count()).select_from(ApiToken).where(
            ApiToken.owner_id == user.id, ApiToken.revoked_at.is_(None), ApiToken.expires_at > utcnow()))
        if count >= 20:
            abort(409, description="Maximal 20 aktive API-Tokens. Bitte zuerst einen Token widerrufen.")
        record = ApiToken(owner_id=user.id, name=name, prefix=raw[:12], token_hash=token_digest(raw),
                          client_id=config.client_id, expires_at=utcnow() + timedelta(days=days))
        db.add(record)
        db.flush()
    return raw, record


def resolve_api_user():
    settings, sessions = dependencies()
    return resolve_bearer_user(settings, sessions, request.headers.get("Authorization", ""))


def resolve_bearer_user(settings, sessions, authorization):
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not re.fullmatch(r"dit_[A-Za-z0-9_-]{43}", parts[1]):
        return None
    try:
        config = load_config(settings, sessions)
    except M365Error:
        return None
    with sessions.begin() as db:
        row = db.execute(select(ApiToken, User).join(User, User.id == ApiToken.owner_id).where(
            ApiToken.token_hash == token_digest(parts[1]), ApiToken.revoked_at.is_(None),
            ApiToken.expires_at > utcnow(), ApiToken.client_id == config.client_id,
            User.active.is_(True), User.tenant_id == config.tenant_id)).first()
        if not row:
            return None
        credential, user = row
        credential.last_used_at = utcnow()
    return user


def render_keys(new_token=None):
    with current_app.extensions["sessions"]() as db:
        tokens = db.scalars(select(ApiToken).where(ApiToken.owner_id == current_user().id)
                           .order_by(ApiToken.created_at.desc())).all()
    return render_template("api_keys.html", tokens=tokens, new_token=new_token,
                           api_url=current_app.extensions["settings"].base_url + "/api/v1", now=utcnow())


@bp.route("", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        raw, _ = issue_token(*dependencies(), current_user(), request.form.get("name", "").strip(),
                             request.form.get("days", type=int))
        return render_keys(raw), 201
    return render_keys()


@bp.post("/<uuid:token_id>/revoke")
def revoke(token_id):
    with current_app.extensions["sessions"].begin() as db:
        token = db.scalar(select(ApiToken).where(ApiToken.id == token_id, ApiToken.owner_id == current_user().id)
                          .with_for_update())
        if not token:
            abort(404)
        token.revoked_at = utcnow()
    flash("API-Token widerrufen.", "success")
    return redirect(url_for("api_keys.index"), code=303)
