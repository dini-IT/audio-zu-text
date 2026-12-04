# SPDX-License-Identifier: AGPL-3.0-only
"""Durable MCP imports and owner-bound idempotency fingerprints."""
from alembic import op
import sqlalchemy as sa

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("jobs", sa.Column("request_fingerprint", sa.String(64)))
    op.add_column("jobs", sa.Column("remote_url_ciphertext", sa.Text()))


def downgrade():
    raise RuntimeError("Importaufträge müssen vor einem Downgrade abgeschlossen und gesichert werden.")
