# SPDX-License-Identifier: AGPL-3.0-only
"""Promptly persist short-lived file references independently of noScribe."""
import signal
import threading
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .config import Settings
from .file_imports import claim_import, process_import
from .queue import recover_stale_jobs


def main():
    settings = Settings.from_env()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    sessions = sessionmaker(engine, expire_on_commit=False)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())

    def tick():
        Path("/tmp/importer-heartbeat").touch()

    try:
        while not stop.is_set():
            tick()
            recover_stale_jobs(sessions, settings.lease_seconds)
            job = claim_import(sessions)
            if job:
                process_import(settings, sessions, job, tick)
            else:
                stop.wait(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
