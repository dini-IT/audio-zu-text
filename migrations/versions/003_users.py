# SPDX-License-Identifier: AGPL-3.0-only
"""Entra application identities and mandatory ownership; quarantine legacy uploads."""
import uuid

from alembic import op
import sqlalchemy as sa

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("object_id", sa.String(36), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("username", sa.String(255), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("tenant_id", "object_id", name="uq_user_identity"),
        sa.CheckConstraint("role IN ('user', 'admin')", name="user_role"))
    op.add_column("m365_connections", sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id")))
    connection = op.get_bind()
    identities = {}
    for record in connection.execute(sa.text("SELECT id, tenant_id, object_id, display_name, username FROM m365_connections")).mappings():
        key = (record["tenant_id"], record["object_id"])
        if key not in identities:
            identities[key] = uuid.uuid4()
            connection.execute(sa.text("""INSERT INTO users
                (id, tenant_id, object_id, display_name, username, role, active, created_at)
                VALUES (:id, :tenant, :object, :name, :username, 'user', true, now())"""),
                dict(id=identities[key], tenant=key[0], object=key[1], name=record["display_name"], username=record["username"]))
        connection.execute(sa.text("UPDATE m365_connections SET owner_id=:owner WHERE id=:id"),
                           dict(owner=identities[key], id=record["id"]))
    op.alter_column("m365_connections", "owner_id", nullable=False)
    op.create_index("ix_m365_connections_owner_id", "m365_connections", ["owner_id"])
    op.create_unique_constraint("uq_connection_owner", "m365_connections", ["id", "owner_id"])
    op.add_column("jobs", sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id")))
    op.add_column("jobs", sa.Column("legacy_unassigned", sa.Boolean(), nullable=False, server_default=sa.false()))
    connection.execute(sa.text("UPDATE jobs j SET owner_id=c.owner_id FROM m365_connections c WHERE j.connection_id=c.id"))
    connection.execute(sa.text("UPDATE jobs SET legacy_unassigned=true WHERE owner_id IS NULL"))
    op.create_check_constraint("job_owner_required", "jobs",
        "(owner_id IS NOT NULL AND NOT legacy_unassigned) OR (owner_id IS NULL AND legacy_unassigned)")
    op.create_foreign_key("fk_job_connection_owner", "jobs", "m365_connections", ["connection_id", "owner_id"], ["id", "owner_id"])
    op.create_index("ix_jobs_owner_created", "jobs", ["owner_id", "created_at"])
    # Old sessions have no verified application identity or app role.
    connection.execute(sa.text("DELETE FROM browser_sessions"))
    op.add_column("browser_sessions", sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id")))
    op.create_index("ix_browser_sessions_user_id", "browser_sessions", ["user_id"])
    op.create_table("audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("target_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("affected_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    raise RuntimeError("Die Benutzertrennung darf nicht durch einen automatischen Downgrade entfernt werden.")
