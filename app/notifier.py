# SPDX-License-Identifier: AGPL-3.0-only
import signal
import threading
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from .config import Settings
from .webhooks import dispatch_next


def main():
    settings = Settings.from_env()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    sessions = sessionmaker(engine, expire_on_commit=False)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    try:
        while not stop.is_set():
            Path("/tmp/notifier-heartbeat").touch()
            if not dispatch_next(settings, sessions):
                stop.wait(3)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
