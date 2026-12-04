# SPDX-License-Identifier: AGPL-3.0-only
"""Database transcripts, encrypted sessions and Microsoft 365 sources."""
from alembic import op
import sqlalchemy as sa

revision = "002"
down_revision = "001"


def upgrade():
    op.create_table("integration_config",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("client_id", sa.String(36), nullable=False),
        sa.Column("secret_ciphertext", sa.Text(), nullable=False))
    op.create_table("m365_connections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("object_id", sa.String(36), nullable=False),
        sa.Column("client_id", sa.String(36), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("username", sa.String(255), nullable=False),
        sa.Column("home_account_id", sa.String(255), nullable=False),
        sa.Column("cache_ciphertext", sa.Text()),
        sa.Column("connected_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "object_id", "client_id", name="uq_m365_account"))
    op.create_table("browser_sessions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_browser_sessions_expires_at", "browser_sessions", ["expires_at"])
    op.create_table("transcripts",
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), primary_key=True),
        sa.Column("text_content", sa.Text(), nullable=False),
        sa.Column("html_content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.add_column("jobs", sa.Column("source", sa.String(16), nullable=False, server_default="local"))
    op.add_column("jobs", sa.Column("connection_id", sa.Uuid(), sa.ForeignKey("m365_connections.id")))
    for name in ("drive_id", "item_id"):
        op.add_column("jobs", sa.Column(name, sa.String(512)))
    for name in ("source_version", "source_url", "source_path"):
        op.add_column("jobs", sa.Column(name, sa.Text()))
    op.add_column("jobs", sa.Column("audio_sha256", sa.String(64)))
    op.add_column("jobs", sa.Column("imported_at", sa.DateTime(timezone=True)))
    op.add_column("jobs", sa.Column("request_key", sa.String(64)))
    op.create_unique_constraint("uq_jobs_request_key", "jobs", ["request_key"])
    op.drop_constraint("job_status", "jobs", type_="check")
    op.create_check_constraint("job_status", "jobs", "status IN ('queued', 'importing', 'running', 'completed', 'failed')")


def downgrade():
    # Returning to v0.1 would discard the only authoritative transcript copies.
    raise RuntimeError("Downgrade benötigt einen geprüften Export der Datenbanktranskripte.")
