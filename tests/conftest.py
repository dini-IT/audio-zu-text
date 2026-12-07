# SPDX-License-Identifier: AGPL-3.0-only
import io
import os
import re
import wave
import time

import pytest
from cryptography.fernet import Fernet
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app import create_app
from app.config import Settings
from app.m365_auth import cipher
from app.models import EntraIdentity, IntegrationConfig, RetentionSettings, User

TENANT = '11111111-1111-1111-1111-111111111111'
CLIENT = '22222222-2222-2222-2222-222222222222'
OBJECT = '33333333-3333-3333-3333-333333333333'


def sign_in(client, user, base_url=None):
    options = {'base_url': base_url} if base_url else {}
    with client.session_transaction(**options) as browser:
        browser.update(user_id=str(user.id), auth_tenant=user.entra.tenant_id,
                       auth_client=CLIENT, auth_until=time.time() + 3600)
    return client


@pytest.fixture(scope="session", autouse=True)
def migrate():
    # Tests deliberately require a dedicated PostgreSQL database, never SQLite.
    assert "noscribe_test" in os.environ["TEST_DATABASE_URL"]
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture
def app(tmp_path):
    settings = Settings(database_url=os.environ["TEST_DATABASE_URL"], data_dir=tmp_path,
                        secret_key="test-secret", max_upload_mb=1, job_timeout=5,
                        token_key=Fernet.generate_key().decode(), base_url="http://localhost:5050")
    app = create_app(settings)
    app.config["TESTING"] = True
    with app.extensions["db_engine"].begin() as connection:
        connection.execute(text("TRUNCATE TABLE webhook_deliveries, api_tokens, transcripts, jobs, workers, browser_sessions, m365_connections, integration_config, audit_events, login_throttle, local_credentials, entra_login_denials, entra_identities, users, retention_settings"))
    with app.extensions['sessions'].begin() as db:
        db.add(RetentionSettings(id=1))
        db.add(IntegrationConfig(id=1, tenant_id=TENANT, client_id=CLIENT,
                                 secret_ciphertext=cipher(settings).encrypt(b'initial-test-secret').decode()))
        user = User(entra=EntraIdentity(tenant_id=TENANT, object_id=OBJECT), display_name='Test Person',
                    username='person@example.test', role='admin')
        db.add(user)
        db.flush()
        app.config['TEST_USER'] = user
    yield app
    app.extensions["db_engine"].dispose()


@pytest.fixture
def client(app):
    return sign_in(app.test_client(), app.config['TEST_USER'])


@pytest.fixture
def token(client):
    page = client.get("/").get_data(as_text=True)
    return re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)


@pytest.fixture
def audio_bytes():
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 16000)
    return output.getvalue()


@pytest.fixture
def upload(client, token, audio_bytes):
    def do_upload(filename="Sprachnotiz.wav", **fields):
        return client.post("/jobs", data={"audio": (io.BytesIO(audio_bytes), filename),
                           "csrf_token": token, "language": "de", "speakers": "none", **fields},
                           headers={"Accept": "application/json"})
    return do_upload
