# SPDX-License-Identifier: AGPL-3.0-only
from alembic import context
from sqlalchemy import create_engine, pool
from app.config import Settings
from app.models import Base

engine = create_engine(Settings.from_env().database_url, poolclass=pool.NullPool)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()

