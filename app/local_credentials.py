# SPDX-License-Identifier: AGPL-3.0-only
"""Password verification, authenticator steps and initial credential provisioning."""
import base64
import hashlib
import hmac
import re
import secrets
import time
from datetime import timedelta
from pathlib import Path

from cryptography.exceptions import InvalidKey
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from sqlalchemy import select

from .models import InstallationAuth, LocalCredential, User, utcnow


def login_name(value):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value):
        raise ValueError("Benutzername: 1–64 Buchstaben, Zahlen, Punkte, Bindestriche oder Unterstriche.")
    return value.lower()


def password_policy(value):
    if not 15 <= len(value) <= 128:
        raise ValueError("Das Passwort muss 15 bis 128 Zeichen lang sein.")
    compact = "".join(value.casefold().split())
    common = {"correcthorsebatterystaple", "iloveyou", "letmein", "administrator", "changeme",
              "qwertyuiopasdfghjkl", "abcdefghijklmnopqrstuvwxyz", "diesisteinpasswort"}
    if (not compact or len(set(compact)) < 5 or compact in common
            or re.fullmatch(r"(?:password|passwort|admin|qwerty|welcome|willkommen|1234567890)[\d!_.-]*", compact)
            or re.fullmatch(r"(.{1,12})\1+", compact)):
        raise ValueError("Dieses Passwort ist zu häufig oder leicht zu erraten. Wähle eine eigene Passphrase.")


def keyed(settings, purpose, data=b""):
    return hmac.digest(settings.secret_key.encode(), b"local/" + purpose + b"\x00" + data, hashlib.sha256)


def hash_password(settings, value):
    return Argon2id(salt=secrets.token_bytes(16), length=32, iterations=3, lanes=4,
                    memory_cost=65536, secret=keyed(settings, b"password")).derive_phc_encoded(value.encode())


def matches_password(settings, stored, value):
    if not 1 <= len(value) <= 128:
        return False
    try:
        Argon2id.verify_phc_encoded(value.encode(), stored, secret=keyed(settings, b"password"))
        return True
    except InvalidKey:
        return False


def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def factor_cipher(settings):
    return Fernet(base64.urlsafe_b64encode(keyed(settings, b"totp")))


def totp_factor(secret):
    return TOTP(base64.b32decode(secret), 6, hashes.SHA1(), 30)


def confirm_factor(credential, secret, code):
    if not re.fullmatch(r"[0-9]{6}", code):
        return False
    factor = totp_factor(secret)
    now = int(time.time()) // 30
    for step in (now, now - 1, now + 1):
        if step > credential.last_step and hmac.compare_digest(factor.generate(step * 30), code.encode()):
            credential.last_step = step
            return True
    return False


def add_local_account(db, settings, username, password, *, bootstrap=False):
    login = login_name(username)
    password_policy(password)
    user = User(username=username, display_name=username, role="admin" if bootstrap else "user")
    db.add(user)
    db.flush()
    cred = LocalCredential(user_id=user.id, login=login, password_hash=hash_password(settings, password),
                           initial_until=utcnow() + timedelta(hours=48), bootstrap=bootstrap)
    db.add(cred)
    return cred


def bootstrap_admin(settings, sessions, username, secret_path, *, reissue=False):
    with sessions.begin() as db:
        installation = db.scalar(select(InstallationAuth).where(InstallationAuth.id == 1).with_for_update())
        if not installation or installation.mode != settings.auth_mode:
            raise ValueError("AUTH_MODE passt nicht zur Datenbank.")
        if installation.mode != "local":
            if reissue:
                raise ValueError("Dieser Befehl gilt für lokale Konten.")
            return
        existing = db.scalar(select(LocalCredential).where(LocalCredential.bootstrap.is_(True)).with_for_update())
        if existing and not reissue:
            return
        if reissue and (not existing or existing.initial_until is None):
            raise ValueError("Ein neues Initialpasswort ist nur vor dem ersten Passwortwechsel möglich.")
        if not secret_path or not Path(secret_path).is_file():
            raise ValueError("Datei für LOCAL_ADMIN_INITIAL_PASSWORD_FILE fehlt.")
        value = Path(secret_path).read_text(encoding="utf-8").removesuffix("\n").removesuffix("\r")
        if existing:
            password_policy(value)
            existing.password_hash = hash_password(settings, value)
            existing.initial_until = utcnow() + timedelta(hours=48)
            db.get(User, existing.user_id).access_reset_at = utcnow()
        else:
            add_local_account(db, settings, username, value, bootstrap=True)
