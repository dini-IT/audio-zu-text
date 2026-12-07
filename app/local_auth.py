# SPDX-License-Identifier: AGPL-3.0-only
"""Browser sign-in. A limited setup session never grants access to recordings."""
import hashlib
import secrets
import time
import uuid
from datetime import timedelta

import segno
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from .accounts import revoke_credentials
from .auth import current_user, dependencies, require_admin
from .local_credentials import (add_local_account, confirm_factor, factor_cipher, hash_password, keyed,
                                matches_password, new_totp_secret, password_policy, totp_factor)
from .models import AuditEvent, LocalCredential, LoginThrottle, User, utcnow

bp = Blueprint("local_auth", __name__, url_prefix="/auth/local")
PENDING_SECONDS = 600


def credential_row(db, *criteria):
    return db.execute(select(User, LocalCredential).join(LocalCredential, LocalCredential.user_id == User.id)
                      .where(*criteria).with_for_update(of=(User, LocalCredential))).first()


def limits(db, settings, name):
    # Bounded key space, including invented names. Row locks serialize concurrent attempts.
    now = utcnow()
    rows = []
    for kind, raw, maximum in (("peer", request.remote_addr or "", 100), ("login", name.casefold(), 8)):
        bucket = kind + keyed(settings, kind.encode(), raw.encode()).hex()[:4]
        db.execute(insert(LoginThrottle).values(bucket=bucket, attempts=0, until=now)
                   .on_conflict_do_nothing(index_elements=[LoginThrottle.bucket]))
        row = db.scalar(select(LoginThrottle).where(LoginThrottle.bucket == bucket).with_for_update())
        if row.until <= now:
            row.until, row.attempts = now + timedelta(minutes=5), 0
        if row.attempts >= maximum:
            abort(429, description="Zu viele Versuche. Bitte in fünf Minuten erneut versuchen.")
        rows.append(row)
    return rows


def record_failure(rows):
    for row in rows:
        row.attempts += 1


def rotate_session(**values):
    session.clear()
    session.rotate()
    session.update(values)


def pending(user, stage, factor_time=0):
    rotate_session(local_pending=str(user.id), pending_name=user.username, stage=stage, epoch=user.access_epoch,
                   until=time.time() + PENDING_SECONDS, factor_time=factor_time)
    return redirect(url_for("local_auth.setup"), code=303)


def signed_in(user, factor_time=0):
    user.last_login_at = utcnow()
    rotate_session(user_id=str(user.id), auth_method="local", access_epoch=user.access_epoch,
                   auth_until=time.time() + 12 * 3600, factor_time=factor_time)
    return redirect(url_for("index"), code=303)


def login():
    if current_user():
        return redirect(url_for("index"))
    if request.method == "GET":
        return render_template("local_login.html")
    settings, sessions = dependencies()
    username = request.form.get("username", "")[:65]
    password = request.form.get("password", "")
    with sessions.begin() as db:
        attempts = limits(db, settings, username)
        row = credential_row(db, LocalCredential.login == username.lower())
        stored = row[1].password_hash if row else current_app.extensions["local_dummy_hash"]
        valid = matches_password(settings, stored, password)
        if not valid or not row or not row[0].active or (row[1].initial_until and row[1].initial_until <= utcnow()):
            record_failure(attempts)
            return render_template("local_login.html", problem="Anmeldung fehlgeschlagen. Prüfe deine Zugangsdaten."), 401
        user, cred = row
        if cred.initial_until:
            return pending(user, "password")
        if cred.totp_secret:
            return pending(user, "otp")
        if user.role == "admin":
            return pending(user, "enroll")
        if not cred.recovery_hashes:
            return pending(user, "codes")
        return signed_in(user)


def stored_factor(settings, cred, code):
    return bool(cred.totp_secret and confirm_factor(cred, factor_cipher(settings).decrypt(cred.totp_secret.encode()).decode(), code))


def recovery_digest(settings, user, code):
    return keyed(settings, b"recovery", user.id.bytes + code.strip().encode()).hex()


def new_password(settings, cred):
    value = request.form.get("new_password", "")
    password_policy(value)
    if value != request.form.get("confirm_password", ""):
        raise ValueError("Die neuen Passwörter stimmen nicht überein.")
    if matches_password(settings, cred.password_hash, value):
        raise ValueError("Wähle ein anderes Passwort als das bisherige.")
    cred.password_hash = hash_password(settings, value)
    cred.initial_until = None


@bp.route("/setup", methods=["GET", "POST"])
def setup():
    settings, sessions = dependencies()
    if not session.get("local_pending") or session.get("until", 0) <= time.time():
        return redirect(url_for("auth.login"), code=303)
    with sessions.begin() as db:
        stage = session["stage"]
        attempts = (limits(db, settings, session["pending_name"])
                    if request.method == "POST" and stage in {"enroll", "replace_factor", "otp"} else [])
        row = credential_row(db, User.id == uuid.UUID(session["local_pending"]))
        if not row or not row[0].active or row[0].access_epoch != session.get("epoch"):
            return redirect(url_for("auth.login"), code=303)
        user, cred = row
        problem = None
        if stage == "password":
            if not cred.initial_until or cred.initial_until <= utcnow():
                return redirect(url_for("auth.login"), code=303)
        if stage in {"password", "recover_password"} and request.method == "POST":
            try:
                new_password(settings, cred)
            except ValueError as exc:
                problem = str(exc)
            else:
                revoke_credentials(db, user, utcnow())
                if stage == "recover_password":
                    return signed_in(user, session.get("factor_time", 0))
                return pending(user, "enroll" if user.role == "admin" else "codes")
        if stage in {"enroll", "replace_factor"}:
            if stage == "enroll" and cred.totp_secret:
                return pending(user, "otp")
            if "enroll_secret" not in session:
                session["enroll_secret"] = new_totp_secret()
        if stage in {"enroll", "replace_factor", "otp"} and request.method == "POST":
            code = request.form.get("code", "").strip()
            if stage in {"enroll", "replace_factor"}:
                # The counter belongs to the individual authenticator key.
                old_step = cred.last_step
                cred.last_step = -1
                valid = confirm_factor(cred, session["enroll_secret"], code)
                if not valid:
                    cred.last_step = old_step
                if valid:
                    cred.totp_secret = factor_cipher(settings).encrypt(session["enroll_secret"].encode()).decode()
                    revoke_credentials(db, user, utcnow())
                    if stage == "replace_factor":
                        cred.recovery_hashes = None
            else:
                valid = stored_factor(settings, cred, code)
            if not valid:
                record_failure(attempts)
                problem = "Der Code ist ungültig oder wurde bereits verwendet."
            elif not cred.recovery_hashes:
                return pending(user, "codes", time.time())
            else:
                return signed_in(user, time.time())
        if stage in {"codes", "replace_codes"}:
            if stage == "replace_codes" and session.get("old_codes") != hashlib.sha256((cred.recovery_hashes or "").encode()).hexdigest():
                return redirect(url_for("auth.login"), code=303)
            if (stage == "codes" and cred.recovery_hashes) or (user.role == "admin" and not cred.totp_secret):
                return redirect(url_for("auth.login"), code=303)
            if "codes" not in session:
                session["codes"] = [secrets.token_hex(12) for _ in range(8)]
            elif request.method == "POST" and request.form.get("saved") == "yes":
                cred.recovery_hashes = "\n".join(recovery_digest(settings, user, code) for code in session["codes"])
                return signed_in(user, session.get("factor_time", 0))
        qr_svg = None
        if stage in {"enroll", "replace_factor"}:
            uri = totp_factor(session["enroll_secret"]).get_provisioning_uri(user.username, "Audio-zu-Text")
            qr_svg = segno.make_qr(uri, error="m").svg_inline(
                light="white", omitsize=True, svgclass="authenticator-qr", title="QR-Code für die Authenticator-App"
            )
        return render_template("local_setup.html", stage=stage, problem=problem, username=user.username, qr_svg=qr_svg)


@bp.route("/recover", methods=["GET", "POST"])
def recover():
    if request.method == "GET":
        return render_template("local_recover.html", lost_factor=request.args.get("factor") == "lost")
    settings, sessions = dependencies()
    name = request.form.get("username", "")[:65]
    with sessions.begin() as db:
        attempts = limits(db, settings, name)
        row = credential_row(db, LocalCredential.login == name.lower())
        if row and row[0].active and row[1].recovery_hashes:
            user, cred = row
            candidate = recovery_digest(settings, user, request.form.get("recovery_code", ""))
            codes = cred.recovery_hashes.splitlines()
            lost_factor = request.form.get("factor") == "lost"
            if lost_factor:
                proof = bool(cred.totp_secret) and matches_password(settings, cred.password_hash, request.form.get("password", ""))
            else:
                proof = candidate in codes and (not cred.totp_secret or stored_factor(settings, cred, request.form.get("code", "")))
            if candidate in codes and proof:
                codes.remove(candidate)
                cred.recovery_hashes = "\n".join(codes)
                if lost_factor:
                    return pending(user, "replace_factor")
                return pending(user, "recover_password", time.time() if cred.totp_secret else 0)
        record_failure(attempts)
        return render_template("local_recover.html", lost_factor=request.form.get("factor") == "lost", problem="Wiederherstellung mit diesen Angaben fehlgeschlagen."), 401


@bp.post("/users")
def create_user():
    actor = require_admin()
    settings, sessions = dependencies()
    initial = secrets.token_urlsafe(24)
    try:
        with sessions.begin() as db:
            admin = credential_row(db, User.id == actor.id)
            if not admin or not admin[0].active or admin[0].role != "admin":
                abort(403)
            cred = add_local_account(db, settings, request.form.get("username", ""), initial)
            db.flush()
            db.add(AuditEvent(actor_id=actor.id, target_id=cred.user_id, action="local_user_created"))
    except ValueError as exc:
        abort(400, description=str(exc))
    except IntegrityError:
        abort(409, description="Dieser Benutzername ist bereits vergeben.")
    return render_template("local_created.html", username=cred.login, initial=initial), 201


def recent_factor(db, actor):
    row = credential_row(db, User.id == actor.id)
    if not row or not row[0].active or row[0].role != "admin" or not row[1].totp_secret:
        abort(403)
    if time.time() - session.get("factor_time", 0) > 300:
        abort(403, description="Bitte bestätige zuerst unter Kontosicherheit deinen Authenticator-Code.")


@bp.route("/security", methods=["GET", "POST"])
def security():
    settings, sessions = dependencies()
    actor = current_user()
    if request.method == "GET":
        with sessions() as db:
            has_factor = bool(db.get(LocalCredential, actor.id).totp_secret)
        return render_template("local_security.html", has_factor=has_factor)
    with sessions.begin() as db:
        attempts = limits(db, settings, actor.username)
        row = credential_row(db, User.id == actor.id)
        if not row or not row[0].active or session.get("access_epoch") != row[0].access_epoch:
            abort(403)
        user, cred = row
        action = request.form.get("action")
        if not matches_password(settings, cred.password_hash, request.form.get("password", "")) or (
                cred.totp_secret and not stored_factor(settings, cred, request.form.get("code", ""))):
            record_failure(attempts)
            return render_template("local_security.html", has_factor=bool(cred.totp_secret),
                                   problem="Passwort oder Authenticator-Code ist ungültig."), 403
        if action == "codes":
            response = pending(user, "replace_codes", time.time() if cred.totp_secret else 0)
            session["old_codes"] = hashlib.sha256((cred.recovery_hashes or "").encode()).hexdigest()
            return response
        if action == "verify" and cred.totp_secret:
            session["factor_time"] = time.time()
            flash("Authenticator bestätigt.", "success")
            return redirect(url_for("local_auth.security"), code=303)
        if action == "enroll" and not cred.totp_secret:
            return pending(user, "enroll")
        if action != "password":
            abort(400)
        try:
            new_password(settings, cred)
        except ValueError as exc:
            return render_template("local_security.html", has_factor=bool(cred.totp_secret), problem=str(exc)), 400
        revoke_credentials(db, user, utcnow(), keep_session=session.sid)
        return signed_in(user, time.time() if cred.totp_secret else 0)
