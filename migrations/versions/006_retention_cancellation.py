# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in retention policies and acknowledged job cancellation."""
from alembic import op
import sqlalchemy as sa

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("retention_days", sa.Integer(), nullable=True))
    op.create_check_constraint("user_retention_days", "users", "retention_days IS NULL OR retention_days BETWEEN 1 AND 3650")
    op.create_table("retention_settings",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("days", sa.Integer(), nullable=True),
        sa.CheckConstraint("id = 1", name="retention_singleton"),
        sa.CheckConstraint("days IS NULL OR days BETWEEN 1 AND 3650", name="global_retention_days"))
    op.execute("INSERT INTO retention_settings (id, days) VALUES (1, NULL)")
    op.drop_constraint("job_status", "jobs", type_="check")
    op.create_check_constraint("job_status", "jobs",
        "status IN ('queued', 'importing', 'running', 'cancelling', 'cancelled', 'completed', 'failed')")


def downgrade():
    raise RuntimeError("Aufbewahrungsregeln und Abbrüche müssen vor einem Downgrade gesichert und geprüft werden.")
