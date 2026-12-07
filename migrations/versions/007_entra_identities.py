# SPDX-License-Identifier: AGPL-3.0-only
"""Separate Entra sign-in from recording ownership without rewriting credentials."""
import logging

import sqlalchemy as sa
from alembic import op

from migrations.identity_preflight_007 import inspect_006, require_unambiguous

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade():
    db = op.get_bind()
    db.execute(sa.text("LOCK TABLE users, m365_connections IN SHARE ROW EXCLUSIVE MODE"))
    invalid, duplicates, conflicts, _ = inspect_006(db)
    require_unambiguous(invalid, duplicates)
    op.create_table("entra_identities",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("object_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("revoked", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("role_restricted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("tenant_id", "object_id", name="uq_entra_identity"))
    op.execute("""INSERT INTO entra_identities (user_id, tenant_id, object_id)
        SELECT id, tenant_id::uuid, object_id::uuid FROM users""")
    if db.scalar(sa.text("""SELECT EXISTS (SELECT id, tenant_id::uuid, object_id::uuid FROM users
            EXCEPT SELECT user_id, tenant_id, object_id FROM entra_identities)""")):
        raise RuntimeError("Unvollständige Übernahme der Entra-Identitäten.")
    if conflicts:
        db.execute(sa.text("UPDATE m365_connections SET cache_ciphertext=NULL WHERE id = ANY(:ids)"),
                   {"ids": conflicts})
        logging.getLogger("alembic.runtime.migration").warning("Isolierte Microsoft-Dateiverbindungen: %s", conflicts)
    op.create_table("entra_login_denials",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True),
        sa.Column("object_id", sa.Uuid(), primary_key=True),
        sa.Column("denied_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_entra_login_denials_denied_at", "entra_login_denials", ["denied_at"])
    op.add_column("users", sa.Column("access_reset_at", sa.DateTime(timezone=True)))
    op.drop_constraint("uq_user_identity", "users", type_="unique")
    op.drop_column("users", "tenant_id")
    op.drop_column("users", "object_id")


def downgrade():
    raise RuntimeError("Vor der Wiederfreigabe das konsistente Backup von Schema 006 wiederherstellen.")
