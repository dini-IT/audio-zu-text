# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in retention of whole recordings, including files and database artifacts."""
import logging
import shutil
from datetime import timedelta

from sqlalchemy import and_, delete, literal, or_, select

from .models import Job, RetentionSettings, Transcript, User, WebhookDelivery, utcnow
from .storage import job_dir

logger = logging.getLogger(__name__)
TERMINAL = ("completed", "failed", "cancelled")


def effective_days(personal, central):
    values = [value for value in (personal, central) if value is not None]
    return min(values) if values else None


def parse_days(value):
    value = value.strip()
    if not value:
        return None
    if not value.isascii() or not value.isdigit() or not 1 <= int(value) <= 3650:
        raise ValueError("Bitte 1 bis 3650 Tage eingeben oder das Feld leer lassen.")
    return int(value)


def purge_expired(settings, sessions, *, now=None, limit=20, tick=lambda: None):
    """Delete only terminal, expired jobs; recheck policy under locks per job.

    Files are removed before the database transaction commits. A filesystem error
    retains the row so a later pass can retry, including after partial deletion or
    a process crash. UUID directories never follow user-provided filenames/links.
    """
    now = now or utcnow()
    with sessions() as db:
        central = db.scalar(select(RetentionSettings.days).where(RetentionSettings.id == 1))
        conditions = [and_(User.retention_days.is_not(None),
            Job.finished_at <= literal(now) - User.retention_days * literal(timedelta(days=1)))]
        if central is not None:
            conditions.append(Job.finished_at <= now - timedelta(days=central))
        identities = db.scalars(select(Job.id).outerjoin(User, User.id == Job.owner_id)
            .where(Job.status.in_(TERMINAL), Job.lease_token.is_(None), or_(*conditions))
            .order_by(Job.finished_at, Job.id).limit(limit)).all()
    removed = 0
    for identity in identities:
        tick()
        try:
            with sessions.begin() as db:
                job = db.scalar(select(Job).where(Job.id == identity).with_for_update(skip_locked=True))
                if not job or job.status not in TERMINAL or job.lease_token or not job.finished_at:
                    continue
                policy = db.scalar(select(RetentionSettings).where(RetentionSettings.id == 1)
                                   .with_for_update(read=True))
                owner = db.scalar(select(User).where(User.id == job.owner_id).with_for_update(read=True)) if job.owner_id else None
                days = effective_days(owner.retention_days if owner else None, policy.days if policy else None)
                if days is None or job.finished_at > now - timedelta(days=days):
                    continue
                directory = job_dir(settings, job.id)
                if directory.is_symlink():
                    raise OSError("Aufnahmeverzeichnis ist ein symbolischer Link")
                if directory.exists():
                    shutil.rmtree(directory)
                db.execute(delete(Transcript).where(Transcript.job_id == job.id))
                db.execute(delete(WebhookDelivery).where(WebhookDelivery.job_id == job.id))
                db.delete(job)
            removed += 1
        except OSError:
            logger.warning("Aufbewahrung: Dateien eines abgelaufenen Auftrags konnten nicht entfernt werden; erneuter Versuch folgt.")
    return removed
