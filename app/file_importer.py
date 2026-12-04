# SPDX-License-Identifier: AGPL-3.0-only
"""Promptly persist short-lived file references independently of noScribe."""
import logging
import signal
import threading
import time
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .config import Settings
from .file_imports import claim_import, process_import
from .queue import recover_stale_jobs
from .retention import purge_expired


def main():
    settings = Settings.from_env()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    sessions = sessionmaker(engine, expire_on_commit=False)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())

    def tick():
        Path("/tmp/importer-heartbeat").touch()

    next_cleanup = 0
    try:
        while not stop.is_set():
            tick()
            recover_stale_jobs(sessions, settings.lease_seconds)
            if time.monotonic() >= next_cleanup:
                try:
                    purge_expired(settings, sessions, tick=tick)
                except Exception:
                    logging.exception("Aufbewahrung konnte nicht geprüft werden; erneuter Versuch folgt.")
                next_cleanup = time.monotonic() + 60
            job = claim_import(sessions)
            if job:
                process_import(settings, sessions, job, tick)
            else:
                stop.wait(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
