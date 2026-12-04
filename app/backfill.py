# SPDX-License-Identifier: AGPL-3.0-only
"""Idempotently import existing successful transcripts without modifying files."""
import logging

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import sessionmaker

from .config import Settings
from .models import Job, Transcript, utcnow
from .noscribe import transcript_text
from .storage import job_dir

logger = logging.getLogger(__name__)


def backfill(settings, sessions):
    imported, missing = 0, []
    with sessions() as db:
        ids = db.scalars(select(Job.id).outerjoin(Transcript).where(
            Job.status == "completed", Transcript.job_id.is_(None))).all()
    for job_id in ids:
        directory = job_dir(settings, job_id)
        html_path, text_path = directory / "transcript.html", directory / "transcript.txt"
        if not html_path.is_file():
            missing.append(str(job_id))
            logger.warning("Kein HTML-Transkript für Auftrag %s; bestehende Dateien bleiben erhalten.", job_id)
            continue
        html_content = html_path.read_text(encoding="utf-8")
        text_content = text_path.read_text(encoding="utf-8") if text_path.is_file() else transcript_text(html_path)
        with sessions.begin() as db:
            result = db.scalar(insert(Transcript).values(job_id=job_id, text_content=text_content,
                html_content=html_content, created_at=utcnow()).on_conflict_do_nothing(
                    index_elements=[Transcript.job_id]).returning(Transcript.job_id))
            imported += int(result is not None)
    return {"imported": imported, "missing": missing}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_env()
    engine = create_engine(settings.database_url)
    print(backfill(settings, sessionmaker(engine)))
