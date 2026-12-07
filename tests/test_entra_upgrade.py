# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise schema 006 credentials through the actual web, REST, and MCP entry points."""
import base64
import hashlib
import json
import re
import secrets
import time
import uuid
from dataclasses import replace

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from itsdangerous import URLSafeTimedSerializer
from sqlalchemy import create_engine, text

from app import create_app
from app.config import Settings
from app.storage import job_dir
from conftest import CLIENT, OBJECT, TENANT
from migrations.identity_preflight_007 import inspect_006
from test_mcp import http_server, rpc


@pytest.fixture
def schema_006(app, monkeypatch):
    url = Settings.from_env().database_url
    assert url.database == "noscribe_test"
    name = "noscribe_test_006_" + uuid.uuid4().hex
    control = create_engine(url, isolation_level="AUTOCOMMIT")
    with control.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    monkeypatch.setenv("POSTGRES_DB", name)
    settings = replace(app.extensions["settings"], database_url=url.set(database=name),
                       m365_tenant_id=TENANT, m365_client_id=CLIENT, m365_client_secret="test-credential")
    site = create_app(settings)
    try:
        command.upgrade(Config("alembic.ini"), "006")
        yield site, site.extensions["db_engine"]
    finally:
        site.extensions["db_engine"].dispose()
        with control.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{name}"'))
        control.dispose()


def add_account(db, object_id, *, tenant=TENANT, role="user", active=True, signed_in=True):
    account = uuid.uuid4()
    db.execute(text("""INSERT INTO users
        (id, tenant_id, object_id, display_name, username, role, active, retention_days, created_at, last_login_at)
        VALUES (:id,:tenant,:oid,'Gleicher Name','gleich@example.test',:role,:active,45,now(),
                CASE WHEN :signed THEN now() END)"""),
        dict(id=account, tenant=tenant, oid=object_id, role=role, active=active, signed=signed_in))
    return account


def credentials_006(db, secret, owner, *, tenant=TENANT, client=CLIENT, expired=False, revoked=False):
    # Freeze the v0.4.0 formats independently of the implementation under test.
    raw = "dit_" + secrets.token_urlsafe(32)
    db.execute(text("""INSERT INTO api_tokens
        (id,owner_id,name,prefix,token_hash,client_id,created_at,expires_at,revoked_at)
        VALUES (:id,:owner,'Existing',:prefix,:digest,:client,now(),now() +
            CASE WHEN :expired THEN interval '-1 hour' ELSE interval '1 hour' END,
            CASE WHEN :revoked THEN now() END)"""),
        dict(id=uuid.uuid4(), owner=owner, prefix=raw[:12], digest=hashlib.sha256(raw.encode()).hexdigest(),
             client=client, expired=expired, revoked=revoked))
    sid = secrets.token_hex(32)
    key = base64.urlsafe_b64encode(hashlib.sha256(("server-session:" + secret).encode()).digest())
    payload = dict(user_id=str(owner), auth_client=client, auth_tenant=tenant,
                   auth_until=time.time() + (-3600 if expired else 3600))
    ciphertext = Fernet(key).encrypt(json.dumps(payload).encode()).decode()
    db.execute(text("""INSERT INTO browser_sessions (id,user_id,payload,expires_at)
        VALUES (:id,:owner,:payload,now()+interval '2 hours')"""), dict(id=sid, owner=owner, payload=ciphertext))
    return URLSafeTimedSerializer(secret, salt="browser-session-v2").dumps(sid), raw


def add_recording(db, settings, owner, audio):
    job = uuid.uuid4()
    db.execute(text("""INSERT INTO jobs
        (id,owner_id,legacy_unassigned,filename,extension,size_bytes,duration_seconds,language,
         speakers,model,status,created_at,attempts) VALUES (:id,:owner,:legacy,'Bestand.wav','.wav',
         :size,1,'de','none','small','completed',now(),1)"""),
        dict(id=job, owner=owner, legacy=owner is None, size=len(audio)))
    db.execute(text("""INSERT INTO transcripts VALUES (:id,:body,:html,now())"""),
               dict(id=job, body=f"Text {job}", html=f"<p>{job}</p>"))
    directory = job_dir(settings, job)
    directory.mkdir(parents=True)
    (directory / "original.wav").write_bytes(audio)
    return job


def inventory(db, settings):
    """Compare whole owner and credential sets, including expiration and revocation."""
    accounts = db.execute(text("""SELECT id,display_name,username,role,active,retention_days,
        created_at,last_login_at FROM users ORDER BY id""")).all()
    ownership = db.execute(text("SELECT id,owner_id,legacy_unassigned FROM jobs ORDER BY id")).all()
    transcripts = db.execute(text("SELECT * FROM transcripts ORDER BY job_id")).all()
    audio = [hashlib.sha256((job_dir(settings, row.id) / "original.wav").read_bytes()).digest() for row in ownership]
    tokens = db.execute(text("SELECT * FROM api_tokens ORDER BY id")).all()
    sessions = db.execute(text("SELECT * FROM browser_sessions ORDER BY id")).all()
    return accounts, ownership, transcripts, audio, tokens, sessions


def test_existing_owners_sessions_and_tokens_through_web_rest_mcp(schema_006, audio_bytes):
    site, engine = schema_006
    settings = site.extensions["settings"]
    historical_tenant = str(uuid.uuid4())
    with engine.begin() as db:
        anna = add_account(db, OBJECT)
        admin = add_account(db, str(uuid.uuid4()), role="admin")
        blocked = add_account(db, str(uuid.uuid4()), active=False)
        old = add_account(db, OBJECT, tenant=historical_tenant, signed_in=False)
        target = add_recording(db, settings, anna, audio_bytes)
        for owner in (admin, blocked, old, None):
            add_recording(db, settings, owner, audio_bytes + str(owner).encode())
        cookie, raw = credentials_006(db, settings.secret_key, anna)
        admin_cookie, admin_token = credentials_006(db, settings.secret_key, admin)
        denied = [credentials_006(db, settings.secret_key, blocked),
                  credentials_006(db, settings.secret_key, old, tenant=historical_tenant),
                  credentials_006(db, settings.secret_key, anna, expired=True),
                  credentials_006(db, settings.secret_key, anna, client=str(uuid.uuid4()))]
        _, revoked = credentials_006(db, settings.secret_key, anna, revoked=True)
        assert inspect_006(db) == ([], [], [], 1)
        accounts = db.execute(text("SELECT id,tenant_id,object_id FROM users ORDER BY id")).all()
        before = inventory(db, settings)
    command.upgrade(Config("alembic.ini"), "head")
    with engine.connect() as db:
        assert accounts == db.execute(text("SELECT user_id,tenant_id::text,object_id::text FROM entra_identities ORDER BY user_id")).all()
        assert before == inventory(db, settings)
        assert db.scalar(text("SELECT count(*) FROM m365_connections")) == 0

    browser = site.test_client()
    browser.set_cookie("session", cookie)
    path = f"/jobs/{target}"
    assert browser.get(path + "/files/audio").data == audio_bytes
    assert browser.get(path + "/files/txt").data.decode() == f"Text {target}"
    assert browser.get("/api/jobs").json["total"] == 1
    browser.set_cookie("session", admin_cookie)
    admin_page = browser.get("/admin/").text
    assert str(OBJECT) in admin_page
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', admin_page).group(1)
    assert browser.post(f"/admin/users/{old}/access", data={"active": "false", "csrf_token": csrf}).status_code == 404
    assert browser.get(path).status_code == 404
    assert browser.get(path + "/files/txt").status_code == 404
    assert browser.get("/api/jobs").json["total"] == 1
    api = site.test_client()
    def get(raw, path):
        return api.get("/api/v1" + path, headers={"Authorization": "Bearer " + raw})
    assert get(raw, "/me").json["id"] == str(anna)
    assert get(raw, path + "/transcript").data.decode() == f"Text {target}"
    assert get(admin_token, path + "/transcript").status_code == 404
    assert get(revoked, "/me").status_code == 401
    with http_server(site) as mcp:
        args = {"name": "get_transcript", "arguments": {"job_id": str(target)}}
        assert rpc(mcp, raw, "tools/call", args).json()["result"]["structuredContent"]["text"] == f"Text {target}"
        forbidden = rpc(mcp, admin_token, "tools/call", args).json()["result"]
        assert forbidden["isError"] and "not_found" in str(forbidden)
        for bad_cookie, bad_token in denied:
            browser.set_cookie("session", bad_cookie)
            assert browser.get("/api/jobs").status_code == 401
            assert get(bad_token, "/me").status_code == 401
            assert rpc(mcp, bad_token, "tools/list").status_code == 401


def test_preflight_and_migration_block_ambiguous_identities_atomically(schema_006):
    _, engine = schema_006
    oid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    with engine.begin() as db:
        a, b = add_account(db, oid), add_account(db, oid.upper())
        invalid = add_account(db, "invalid")
        bad, duplicates, _, _ = inspect_006(db)
        assert bad == [invalid] and set(duplicates[0]) == {a, b}
    with pytest.raises(ValueError, match="Uneindeutige"):
        command.upgrade(Config("alembic.ini"), "007")
    with engine.connect() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "006"
        assert db.scalar(text("SELECT to_regclass('entra_identities')")) is None
        assert db.scalar(text("SELECT count(object_id) FROM users")) == 3


def test_conflicting_file_connection_isolated_without_transferring_ownership(schema_006):
    _, engine = schema_006
    good, conflict = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as db:
        owner = add_account(db, OBJECT)
        other_oid = str(uuid.uuid4())
        other = add_account(db, other_oid)
        for conn, oid in [(good, OBJECT), (conflict, other_oid)]:
            db.execute(text("""INSERT INTO m365_connections
                (id,owner_id,tenant_id,object_id,client_id,display_name,username,home_account_id,cache_ciphertext,connected_at)
                VALUES (:id,:owner,:tenant,:oid,:client,'Person','same','home','cached',now())"""),
                dict(id=conn, owner=owner, tenant=TENANT, oid=oid, client=CLIENT))
        assert inspect_006(db)[2] == [conflict]
    command.upgrade(Config("alembic.ini"), "007")
    with engine.connect() as db:
        rows = dict((row.id, (row.owner_id, row.cache_ciphertext)) for row in db.execute(
            text("SELECT id,owner_id,cache_ciphertext FROM m365_connections")))
        assert rows == {good: (owner, "cached"), conflict: (owner, None)}
        assert db.scalar(text("SELECT user_id FROM entra_identities WHERE object_id=:oid"), {"oid": other_oid}) == other
