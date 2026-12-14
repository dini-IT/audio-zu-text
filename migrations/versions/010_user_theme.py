# SPDX-License-Identifier: AGPL-3.0-only
"""Store the appearance preference on each local or Microsoft account."""
from alembic import op
import sqlalchemy as sa

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("theme", sa.String(6), nullable=False, server_default="system"))
    op.create_check_constraint("user_theme", "users", "theme IN ('light', 'dark', 'system')")


def downgrade():
    op.drop_constraint("user_theme", "users", type_="check")
    op.drop_column("users", "theme")
