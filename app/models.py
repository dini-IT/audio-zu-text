# SPDX-License-Identifier: AGPL-3.0-only
import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


SCHEMA_REVISION = "010"


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'admin')", name="user_role"),
                     CheckConstraint("theme IN ('light', 'dark', 'system')", name="user_theme"),
                     CheckConstraint("retention_days IS NULL OR retention_days BETWEEN 1 AND 3650", name="user_retention_days"))
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    entra: Mapped["EntraIdentity | None"] = relationship(lazy="selectin")
    access_reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    display_name: Mapped[str] = mapped_column(String(255))
    username: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="user")
    theme: Mapped[str] = mapped_column(String(6), default="system", server_default="system")
    first_visit: Mapped[bool] = mapped_column(default=True, server_default="true")
    active: Mapped[bool] = mapped_column(default=True)
    retention_days: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def access_epoch(self):
        return self.access_reset_at.isoformat() if self.access_reset_at else ""

    @hybrid_property
    def available(self):
        return self.active and (self.entra is None or not self.entra.revoked)

    @available.inplace.expression
    @classmethod
    def _available_expression(cls):
        return cls.active.is_(True) & ~cls.entra.has(EntraIdentity.revoked.is_(True))


class InstallationAuth(Base):
    __tablename__ = "installation_auth"
    id: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(8))


class LocalCredential(Base):
    __tablename__ = "local_credentials"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    login: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    initial_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    totp_secret: Mapped[str | None] = mapped_column(Text)
    last_step: Mapped[int] = mapped_column(BigInteger, default=-1)
    recovery_hashes: Mapped[str | None] = mapped_column(Text)
    bootstrap: Mapped[bool] = mapped_column(default=False)


class LoginThrottle(Base):
    __tablename__ = "login_throttle"
    bucket: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempts: Mapped[int]
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EntraIdentity(Base):
    __tablename__ = "entra_identities"
    __table_args__ = (UniqueConstraint("tenant_id", "object_id", name="uq_entra_identity"),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    object_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    revoked: Mapped[bool] = mapped_column(default=False, server_default="false")
    role_restricted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EntraLoginDenial(Base):
    """Short-lived ordering record when a denied first login has no account yet."""
    __tablename__ = "entra_login_denials"
    tenant_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    object_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    denied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'importing', 'running', 'cancelling', 'cancelled', 'completed', 'failed')", name="job_status"),
        Index("ix_jobs_status_created", "status", "created_at"),
        Index("ix_jobs_owner_created", "owner_id", "created_at"),
        CheckConstraint("(owner_id IS NOT NULL AND NOT legacy_unassigned) OR (owner_id IS NULL AND legacy_unassigned)", name="job_owner_required"),
        ForeignKeyConstraint(["connection_id", "owner_id"], ["m365_connections.id", "m365_connections.owner_id"], name="fk_job_connection_owner"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(255))
    extension: Mapped[str] = mapped_column(String(12))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    duration_seconds: Mapped[float]
    language: Mapped[str] = mapped_column(String(16))
    speakers: Mapped[str] = mapped_column(String(8))
    model: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(16), default="queued")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[uuid.UUID | None]
    attempts: Mapped[int] = mapped_column(default=0)
    source: Mapped[str] = mapped_column(String(16), default="local", server_default="local")
    connection_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("m365_connections.id"))
    drive_id: Mapped[str | None] = mapped_column(String(512))
    item_id: Mapped[str | None] = mapped_column(String(512))
    source_version: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    source_path: Mapped[str | None] = mapped_column(Text)
    audio_sha256: Mapped[str | None] = mapped_column(String(64))
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    legacy_unassigned: Mapped[bool] = mapped_column(default=False, server_default="false")
    webhook_url_ciphertext: Mapped[str | None] = mapped_column(Text)
    webhook_secret_ciphertext: Mapped[str | None] = mapped_column(Text)
    webhook_base_url: Mapped[str | None] = mapped_column(Text)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    remote_url_ciphertext: Mapped[str | None] = mapped_column(Text)


class Transcript(Base):
    __tablename__ = "transcripts"
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"), primary_key=True)
    text_content: Mapped[str] = mapped_column(Text)
    html_content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RetentionSettings(Base):
    __tablename__ = "retention_settings"
    __table_args__ = (CheckConstraint("id = 1", name="retention_singleton"),
                     CheckConstraint("days IS NULL OR days BETWEEN 1 AND 3650", name="global_retention_days"))
    id: Mapped[int] = mapped_column(primary_key=True)
    days: Mapped[int | None]


class IntegrationConfig(Base):
    __tablename__ = "integration_config"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(36))
    client_id: Mapped[str] = mapped_column(String(36))
    secret_ciphertext: Mapped[str] = mapped_column(Text)


class M365Connection(Base):
    __tablename__ = "m365_connections"
    __table_args__ = (UniqueConstraint("tenant_id", "object_id", "client_id", name="uq_m365_account"),
                     UniqueConstraint("id", "owner_id", name="uq_connection_owner"))
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(36))
    object_id: Mapped[str] = mapped_column(String(36))
    client_id: Mapped[str] = mapped_column(String(36))
    display_name: Mapped[str] = mapped_column(String(255))
    username: Mapped[str] = mapped_column(String(255))
    home_account_id: Mapped[str] = mapped_column(String(255))
    cache_ciphertext: Mapped[str | None] = mapped_column(Text)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)


class BrowserSession(Base):
    __tablename__ = "browser_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    target_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40))
    affected_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Worker(Base):
    __tablename__ = "workers"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    state: Mapped[str] = mapped_column(String(20))
    heartbeat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ApiToken(Base):
    __tablename__ = "api_tokens"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(12))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    client_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"
    __table_args__ = (
        UniqueConstraint("job_id", "job_attempt", name="uq_webhook_job_attempt"),
        CheckConstraint("status IN ('pending', 'delivered', 'failed', 'cancelled')", name="webhook_status"),
        Index("ix_webhook_pending", "status", "next_attempt_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"))
    job_attempt: Mapped[int]
    payload: Mapped[str] = mapped_column(Text)
    url_ciphertext: Mapped[str] = mapped_column(Text)
    secret_ciphertext: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    last_http_status: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
