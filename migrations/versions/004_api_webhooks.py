# SPDX-License-Identifier: AGPL-3.0-only
"""User API tokens and transactional webhook outbox."""
from alembic import op
import sqlalchemy as sa

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("webhook_url_ciphertext", "webhook_secret_ciphertext", "webhook_base_url"):
        op.add_column("jobs", sa.Column(name, sa.Text()))
    op.create_table("api_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("prefix", sa.String(12), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("client_id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)))
    op.create_index("ix_api_tokens_owner_id", "api_tokens", ["owner_id"])
    op.create_table("webhook_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("job_attempt", sa.Integer(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("url_ciphertext", sa.Text(), nullable=False),
        sa.Column("secret_ciphertext", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_http_status", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("job_id", "job_attempt", name="uq_webhook_job_attempt"),
        sa.CheckConstraint("status IN ('pending', 'delivered', 'failed', 'cancelled')", name="webhook_status"))
    op.create_index("ix_webhook_pending", "webhook_deliveries", ["status", "next_attempt_at"])


def downgrade():
    raise RuntimeError("API-Zugangsdaten und Zustellnachweise müssen vor einem Downgrade gesichert werden.")
