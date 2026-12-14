# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise 002 -> 003 with real legacy rows in a separate disposable PostgreSQL DB."""
import uuid

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.config import Settings
from app.models import SCHEMA_REVISION
from conftest import CLIENT, OBJECT, TENANT


def test_upgrade_preserves_transcripts_maps_cloud_accounts_and_quarantines_local(app, monkeypatch):
    original = Settings.from_env()
    name = 'noscribe_test_migration_' + uuid.uuid4().hex
    assert original.database_url.database == 'noscribe_test'
    control = create_engine(original.database_url, isolation_level='AUTOCOMMIT')
    engine = create_engine(original.database_url.set(database=name))
    with control.connect() as db:
        db.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        monkeypatch.setenv('POSTGRES_DB', name)
        command.upgrade(Config('alembic.ini'), '002')
        connection_ids = [uuid.uuid4() for _ in range(3)]
        local_id, cloud_id, second_id = [uuid.uuid4() for _ in range(3)]
        with engine.begin() as db:
            for index, identity in enumerate(connection_ids):
                db.execute(text('''INSERT INTO m365_connections
                    (id,tenant_id,object_id,client_id,display_name,username,home_account_id,cache_ciphertext,connected_at)
                    VALUES (:id,:tenant,:object,:client,'Old name','old@example.test','home','encrypted-cache',now())'''),
                    dict(id=identity, tenant=TENANT, object=OBJECT if index < 2 else str(uuid.uuid4()),
                         client=CLIENT if index != 1 else str(uuid.uuid4())))
            for identity, source, connection in [(local_id,'local',None),(cloud_id,'onedrive',connection_ids[0]),
                                                (second_id,'sharepoint',connection_ids[2])]:
                db.execute(text('''INSERT INTO jobs
                    (id,filename,extension,size_bytes,duration_seconds,language,speakers,model,status,created_at,attempts,source,connection_id)
                    VALUES (:id,'Preserved.wav','.wav',123,2,'de','none','small','completed',now(),1,:source,:connection)'''),
                    dict(id=identity, source=source, connection=connection))
                db.execute(text("INSERT INTO transcripts VALUES (:id,'Preserved text','<p>Preserved text</p>',now())"), dict(id=identity))
            db.execute(text("INSERT INTO browser_sessions VALUES ('legacy-browser','encrypted-old-session',now()+interval '1 hour')"))
        command.upgrade(Config('alembic.ini'), 'head')
        with engine.connect() as db:
            users = db.execute(text('SELECT * FROM users')).mappings().all()
            assert len(users) == 2 and all(user['role'] == 'user' and user['last_login_at'] is None for user in users)
            connections = {row['id']:row for row in db.execute(text('SELECT * FROM m365_connections')).mappings()}
            assert connections[connection_ids[0]]['owner_id'] == connections[connection_ids[1]]['owner_id']
            assert connections[connection_ids[0]]['owner_id'] != connections[connection_ids[2]]['owner_id']
            jobs = {row['id']:row for row in db.execute(text('SELECT * FROM jobs')).mappings()}
            assert jobs[local_id]['owner_id'] is None and jobs[local_id]['legacy_unassigned']
            assert jobs[cloud_id]['owner_id'] == connections[connection_ids[0]]['owner_id']
            assert not jobs[cloud_id]['legacy_unassigned']
            assert jobs[second_id]['owner_id'] == connections[connection_ids[2]]['owner_id']
            assert db.scalar(text("SELECT count(*) FROM transcripts WHERE text_content='Preserved text'")) == 3
            assert db.scalar(text('SELECT count(*) FROM browser_sessions')) == 0
            assert db.scalar(text('SELECT version_num FROM alembic_version')) == SCHEMA_REVISION
            assert all(user['theme'] == 'system' for user in users)
            assert all(not user['first_visit'] for user in users)
            assert all(user['retention_days'] is None for user in users)
            assert db.scalar(text('SELECT count(*) FROM retention_settings WHERE id=1 AND days IS NULL')) == 1
    finally:
        engine.dispose()
        with control.connect() as db:
            db.execute(text(f'DROP DATABASE "{name}"'))
        control.dispose()
