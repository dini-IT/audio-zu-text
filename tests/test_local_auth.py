# SPDX-License-Identifier: AGPL-3.0-only
import base64
import io
import re
import time
import uuid
from dataclasses import replace
from datetime import timedelta

import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.twofactor.totp import TOTP
from sqlalchemy import create_engine, select, text

from app import create_app
from app.config import Settings
from app.local_credentials import bootstrap_admin
from app.models import LocalCredential, User, utcnow

INITIAL = "Initial test credential 9274"
PERSONAL = "Persönliche Testpassphrase 2984"


@pytest.fixture
def local_site(app, monkeypatch, tmp_path):
    url = Settings.from_env().database_url
    assert url.database == "noscribe_test"
    name = "noscribe_test_local_" + uuid.uuid4().hex
    control = create_engine(url, isolation_level="AUTOCOMMIT")
    with control.connect() as db:
        db.execute(text(f'CREATE DATABASE "{name}"'))
    monkeypatch.setenv("POSTGRES_DB", name)
    monkeypatch.setenv("AUTH_MODE", "local")
    settings = replace(app.extensions["settings"], database_url=url.set(database=name), auth_mode="local")
    site = create_app(settings)
    site.testing = True
    try:
        command.upgrade(Config("alembic.ini"), "head")
        path = tmp_path / "initial"
        path.write_text(INITIAL + "\n")
        bootstrap_admin(settings, site.extensions["sessions"], "Admin", path)
        yield site, path
    finally:
        site.extensions["db_engine"].dispose()
        with control.connect() as db:
            db.execute(text(f'DROP DATABASE "{name}"'))
        control.dispose()


def submit(client, path, **fields):
    login = client.get("/auth/login", follow_redirects=True)
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', login.text).group(1)
    return client.post(path, data={**fields, "csrf_token":csrf})


def otp(secret, offset=0):
    return TOTP(base64.b32decode(secret), 6, hashes.SHA1(), 30).generate(int(time.time())+offset*30).decode()


def onboard(client, username, initial, admin=False):
    assert submit(client, "/auth/login", username=username, password=initial).location.endswith("/local/setup")
    assert client.get("/api/jobs").status_code == 401
    assert "Initialpasswort ändern" in client.get("/auth/local/setup").text
    assert "15 bis 128" in submit(client, "/auth/local/setup", new_password="short", confirm_password="short").text
    assert submit(client, "/auth/local/setup", new_password=PERSONAL, confirm_password=PERSONAL).status_code == 303
    secret = None
    if admin:
        response = client.get("/auth/local/setup")
        assert response.cache_control.no_store
        page = response.text
        qr = re.search(r'<svg\b[^>]*class="authenticator-qr"[^>]*>.*?</svg>', page, re.S).group()
        assert "<path" in qr
        secret = re.search(r'id="totp-key" value="([^"]+)"', page).group(1)
        retry = submit(client, "/auth/local/setup", code="invalid").text
        assert qr in retry and secret in retry
        assert client.get("/admin/").status_code == 303
        assert submit(client, "/auth/local/setup", code=otp(secret, -1)).status_code == 303
    page = client.get("/auth/local/setup").text
    assert "authenticator-qr" not in page
    codes = re.search(r'<pre class="api-secret">([^<]+)</pre>', page).group(1).split()
    assert len(set(codes)) == 8
    assert client.get("/api/jobs").status_code == 401
    assert submit(client, "/auth/local/setup", saved="yes").location == "/"
    assert client.get("/api/jobs").status_code == 200
    return secret, codes


def test_local_first_login_restart_and_real_second_factor(local_site, monkeypatch):
    site, path = local_site
    sessions, settings = site.extensions["sessions"], site.extensions["settings"]
    client = site.test_client()
    assert "Mit Microsoft anmelden" not in client.get("/auth/login").text
    assert client.get("/auth/callback").status_code == 404
    assert client.post("/auth/login", data={"username":"admin","password":INITIAL}).status_code == 400
    secret, codes = onboard(client, "ADMIN", INITIAL, admin=True)
    assert "Lokale Konten" in client.get("/admin/").text
    with sessions() as db:
        cred = db.scalar(select(LocalCredential))
        assert cred.initial_until is None and cred.password_hash.startswith("$argon2id$")
        assert PERSONAL not in cred.password_hash and secret not in cred.totp_secret and codes[0] not in cred.recovery_hashes
    path.unlink()
    bootstrap_admin(settings, sessions, "admin", path)
    with pytest.raises(ValueError, match="vor dem ersten Passwortwechsel"):
        bootstrap_admin(settings, sessions, "admin", path, reissue=True)
    fresh = site.test_client()
    assert submit(fresh, "/auth/login", username="admin", password=INITIAL).status_code == 401
    assert submit(fresh, "/auth/login", username="admin", password=PERSONAL).location.endswith("/local/setup")
    challenge = fresh.get("/auth/local/setup").text
    assert "authenticator-qr" not in challenge and 'id="totp-key"' not in challenge
    assert fresh.get("/api/jobs").status_code == 401
    accepted_code = otp(secret)
    assert submit(fresh, "/auth/local/setup", code=accepted_code).location == "/"
    replay = site.test_client()
    submit(replay, "/auth/login", username="admin", password=PERSONAL)
    assert "bereits verwendet" in submit(replay, "/auth/local/setup", code=accepted_code).text
    monkeypatch.setenv("AUTH_MODE","m365")
    with pytest.raises(RuntimeError, match="AUTH_MODE"):
        command.upgrade(Config("alembic.ini"), "head")


def test_local_owners_and_password_reset(local_site, audio_bytes):
    site, _ = local_site
    admin = site.test_client()
    onboard(admin, "admin", INITIAL, admin=True)
    users = []
    for name in ["Anna", "Bea"]:
        response = submit(admin, "/auth/local/users", username=name)
        assert response.status_code == 201
        initial = re.search(r'<pre class="api-secret">([^<]+)</pre>', response.text).group(1)
        listing = admin.get('/admin/users', query_string={'q': name.lower()}).text
        assert name in listing and 'Noch nie' in listing and initial not in listing
        client = site.test_client()
        _, codes = onboard(client, name.lower(), initial)
        users.append((client, codes))
    assert submit(admin, "/auth/local/users", username="ANNA").status_code == 409
    owner, codes = users[0]
    response = submit(owner, "/jobs", audio=(io.BytesIO(audio_bytes),"privat.wav"), language="de", speakers="none")
    assert response.status_code in (302,303)
    job = response.location
    for other in (admin, users[1][0]):
        assert other.get(job).status_code == 404
        assert other.get(job+"/files/audio").status_code == 404
        assert other.get("/api/jobs").json["total"] == 0
    assert owner.get(job+"/files/audio").data == audio_bytes
    assert owner.get("/admin/").status_code == 403
    assert owner.get("/admin/users").status_code == 403
    listing = admin.get("/admin/users").text
    assert 'Anna' in listing and 'Bea' in listing and 'privat.wav' not in listing
    assert admin.post("/admin/legacy/claim").status_code == 404
    assert submit(owner, "/settings/appearance", theme="dark").status_code == 303
    assert 'data-theme="dark"' in owner.get("/settings/appearance").text
    token_page = submit(owner, "/settings/api", name="Private", days="1")
    raw = re.search(r'<pre class="api-secret">([^<]+)</pre>', token_page.text).group(1)
    headers = {"Authorization":"Bearer "+raw}
    assert owner.get("/api/v1/me", headers=headers).status_code == 200
    recovery = site.test_client()
    assert submit(recovery, "/auth/local/recover", username="anna", recovery_code=codes[0]).status_code == 303
    assert submit(recovery, "/auth/local/setup", new_password="Mein neues Testpasswort 388", confirm_password="Mein neues Testpasswort 388").location == "/"
    assert owner.get("/api/jobs").status_code == 401
    assert owner.get("/api/v1/me",headers=headers).status_code == 401
    assert recovery.get(job).status_code == 200
    assert submit(owner, "/auth/local/recover", username="anna", recovery_code=codes[0]).status_code == 401


def test_expired_initial_reissue_and_throttling(local_site):
    site, path = local_site
    sessions = site.extensions["sessions"]
    with sessions.begin() as db:
        db.scalar(select(LocalCredential)).initial_until = utcnow()-timedelta(seconds=1)
    client = site.test_client()
    assert submit(client,"/auth/login", username="admin", password=INITIAL).status_code == 401
    path.write_text("Anderes Initialpasswort 728")
    bootstrap_admin(site.extensions["settings"], sessions, "Admin", path, reissue=True)
    assert submit(client,"/auth/login", username="admin", password="Anderes Initialpasswort 728").status_code == 303
    for i in range(8):
        assert submit(client,"/auth/login", username="unknown", password="invalid").status_code == 401
    assert submit(client,"/auth/login", username="unknown", password="invalid").status_code == 429


def test_replace_lost_authenticator_requires_password_and_recovery_code(local_site):
    site, _ = local_site
    admin, recovery = site.test_client(), site.test_client()
    secret, codes = onboard(admin, "admin", INITIAL, admin=True)
    params = dict(username="admin", factor="lost", recovery_code=codes[0])
    assert submit(recovery, "/auth/local/recover", password="wrong", **params).status_code == 401
    assert submit(recovery, "/auth/local/recover", password=PERSONAL, **params).status_code == 303
    assert recovery.get("/admin/").status_code == 303
    page = recovery.get("/auth/local/setup").text
    assert 'class="authenticator-qr"' in page
    replacement = re.search(r'id="totp-key" value="([^"]+)"', page).group(1)
    assert secret != replacement
    assert submit(recovery, "/auth/local/setup", code=otp(replacement)).status_code == 303
    assert admin.get("/api/jobs").status_code == 401
    assert submit(recovery, "/auth/local/setup", saved="yes").status_code == 200  # display codes before accepting
    assert submit(recovery, "/auth/local/setup", saved="yes").location == "/"
    assert recovery.get("/admin/").status_code == 200
    assert submit(admin, "/auth/local/recover", password=PERSONAL, **params).status_code == 401
