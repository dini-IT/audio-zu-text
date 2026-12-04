# SPDX-License-Identifier: AGPL-3.0-only
import uuid
from datetime import timedelta

from sqlalchemy import case, select, update

from .models import Job, utcnow
from .webhooks import enqueue_webhook


def claim_job(sessions):
    with sessions.begin() as session:
        job = session.scalar(select(Job).where(Job.status == "queued", Job.owner_id.is_not(None),
                             Job.remote_url_ciphertext.is_(None)).order_by(Job.created_at)
                             .with_for_update(skip_locked=True).limit(1))
        if job is None:
            return None
        job.status = "importing" if job.connection_id and not job.imported_at else "running"
        job.started_at = job.heartbeat_at = utcnow()
        job.finished_at, job.error = None, None
        job.lease_token = uuid.uuid4()
        job.attempts += 1
        session.flush()
        session.expunge(job)
        return job


def recover_stale_jobs(sessions, lease_seconds):
    with sessions.begin() as session:
        jobs = session.scalars(update(Job).where(
            Job.status.in_(["importing", "running"]), Job.heartbeat_at < utcnow() - timedelta(seconds=lease_seconds)
        ).values(status="failed", finished_at=utcnow(), lease_token=None, remote_url_ciphertext=None,
                 error=case((Job.remote_url_ciphertext.is_not(None),
                     "Die Dateiübernahme wurde unterbrochen. Bitte eine frische Dateireferenz übergeben."),
                     else_="Die Verarbeitung wurde unterbrochen. Deine Aufnahme ist gespeichert; du kannst sie erneut starten.")).returning(Job)).all()
        for job in jobs:
            enqueue_webhook(session, job)
        return len(jobs)
