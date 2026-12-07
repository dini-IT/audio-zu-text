# SPDX-License-Identifier: AGPL-3.0-only
"""Persist the installation's authentication mode and local sign-in credentials."""
import sqlalchemy as sa
from alembic import op

revision = "008"
down_revision = "007"
branch_labels = depends_on = None


def upgrade():
    mode = op.get_bind().info["auth_mode"]
    op.create_table("installation_auth", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.CheckConstraint("id=1 AND mode IN ('local','m365')", name="valid_installation_auth"))
    op.get_bind().execute(sa.text("INSERT INTO installation_auth VALUES (1,:mode)"), {"mode": mode})
    op.create_table("local_credentials",
        sa.Column("user_id", sa.Uuid, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("login", sa.String(64), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("initial_until", sa.DateTime(timezone=True)),
        sa.Column("totp_secret", sa.Text),
        sa.Column("last_step", sa.BigInteger, nullable=False),
        sa.Column("recovery_hashes", sa.Text),
        sa.Column("bootstrap", sa.Boolean, nullable=False),
        sa.CheckConstraint("login=lower(login)", name="canonical_local_login"))
    op.create_table("login_throttle", sa.Column("bucket", sa.String(64), primary_key=True),
        sa.Column("attempts", sa.Integer, nullable=False), sa.Column("until", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    raise RuntimeError("Zur Rückkehr auf Schema 007 das konsistente Backup verwenden.")
