# SPDX-License-Identifier: AGPL-3.0-only
"""Read-only checks shared by the operator command and the 006 -> 007 migration."""
from sqlalchemy import text


def inspect_006(db):
    if db.scalar(text("SELECT version_num FROM alembic_version")) != "006":
        raise ValueError("Die Identitätsvorprüfung benötigt Schema 006.")
    # pg_input_is_valid accepts the same UUID spellings as the subsequent casts.
    invalid = db.scalars(text("""SELECT id FROM users WHERE NOT
        (pg_input_is_valid(tenant_id, 'uuid') AND pg_input_is_valid(object_id, 'uuid')) ORDER BY id""")).all()
    duplicates = db.execute(text("""WITH valid AS MATERIALIZED (
        SELECT * FROM users WHERE pg_input_is_valid(tenant_id, 'uuid') AND pg_input_is_valid(object_id, 'uuid'))
        SELECT array_agg(id ORDER BY id) FROM valid GROUP BY tenant_id::uuid, object_id::uuid
        HAVING count(*) > 1""")).scalars().all()
    conflicts = db.scalars(text("""WITH valid AS MATERIALIZED (
        SELECT * FROM users WHERE pg_input_is_valid(tenant_id, 'uuid') AND pg_input_is_valid(object_id, 'uuid'))
        SELECT c.id FROM m365_connections c JOIN valid u ON u.id=c.owner_id
        WHERE u.tenant_id::uuid::text <> c.tenant_id OR u.object_id::uuid::text <> c.object_id ORDER BY c.id""")).all()
    legacy = db.scalar(text("SELECT count(*) FROM jobs WHERE legacy_unassigned AND owner_id IS NULL"))
    return invalid, duplicates, conflicts, legacy


def require_unambiguous(invalid, duplicates):
    if invalid or duplicates:
        raise ValueError(f"Uneindeutige Entra-Zuordnung. Ungültige Konto-IDs: {list(map(str, invalid))}. "
                         f"Kollidierende Konten: {[[str(i) for i in group] for group in duplicates]}.")
