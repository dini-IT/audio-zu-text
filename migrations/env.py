# SPDX-License-Identifier: AGPL-3.0-only
from alembic import context
from sqlalchemy import create_engine, pool, text
from app.config import Settings
from app.models import Base

settings = Settings.from_env()
engine = create_engine(settings.database_url, poolclass=pool.NullPool)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        previous = context.get_context().get_current_revision()
        if connection.scalar(text("SELECT to_regclass('installation_auth')")):
            stored = connection.scalar(text("SELECT mode FROM installation_auth WHERE id=1"))
        else:
            stored = 'm365' if previous else settings.auth_mode
        if stored != settings.auth_mode:
            raise RuntimeError("AUTH_MODE passt nicht zur bestehenden Installation. Für einen Wechsel ist eine Migration erforderlich.")
        connection.info['auth_mode'] = stored
        context.run_migrations()

