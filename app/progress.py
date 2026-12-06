# SPDX-License-Identifier: AGPL-3.0-only
"""Attempt-scoped live previews, separate from successfully published transcripts."""
import json
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from .storage import job_dir

PREVIEW_LIMIT = 50_000
SNAPSHOT_LIMIT = 400_000
STAGES = {
    "queued": "In Warteschlange",
    "importing": "Datei wird importiert",
    "recording": "Livestream wird aufgenommen",
    "live_transcribing": "Livestream wird transkribiert",
    "preview_interrupted": "Live-Vorschau unterbrochen · Aufnahme läuft",
    "preparing": "Audio wird vorbereitet",
    "speakers": "Sprecher werden erkannt",
    "transcribing": "Transkription läuft",
    "finalizing": "Transkript wird gespeichert",
    "completed": "Fertig",
    "failed": "Verarbeitung fehlgeschlagen",
    "cancelling": "Wird abgebrochen",
    "cancelled": "Abgebrochen",
}


class ProgressWriter:
    def __init__(self, path, lease_token):
        self.path = Path(path)
        self.lease_token = str(lease_token)
        self.stage, self.percent = "preparing", 0
        self.text, self.truncated = "", False
        self.last_write = 0

    def append(self, text):
        self.text += text
        if len(self.text) > PREVIEW_LIMIT:
            self.text = self.text[-PREVIEW_LIMIT:]
            self.truncated = True

    def set_progress(self, step, value, speakers="none"):
        # Same phase weights as the pinned noScribe GUI, capped until publication.
        if step not in {1, 2, 3} or not math.isfinite(value):
            return
        value = max(0, min(100, value))
        if step == 1:
            percent = value * .05
        elif step == 2:
            percent = 5 + value * .45
        else:
            percent = 50 + value * .5 if speakers != "none" else 5 + value * .95
        self.percent = max(self.percent, min(99, int(percent)))
        self.stage = {1: "preparing", 2: "speakers", 3: "transcribing"}[step]
        self.write()

    def write(self, *, force=False):
        if not force and time.monotonic() - self.last_write < .25:
            return
        snapshot = dict(version=1, lease_token=self.lease_token, stage=self.stage,
                        percent=self.percent, text=self.text, truncated=self.truncated,
                        updated_at=datetime.now(timezone.utc).isoformat())
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, self.path)
        self.last_write = time.monotonic()


def job_progress(settings, job, *, include_text=False):
    stage = "preparing" if job.status == "running" else job.status
    result = dict(stage=stage, label=STAGES[stage],
                  percent=100 if job.status == "completed" else None,
                  updated_at=None)
    if include_text:
        result.update(text="", truncated=False)
    youtube_import = job.status == "importing" and job.source in {"youtube", "youtube_live"}
    if (job.status != "running" and not youtube_import) or not job.lease_token:
        return result
    path = job_dir(settings, job.id) / "attempts" / str(job.attempts) / "progress.json"
    try:
        with path.open("rb") as source:
            raw = source.read(SNAPSHOT_LIMIT + 1)
        if len(raw) > SNAPSHOT_LIMIT:
            return result
        snapshot = json.loads(raw)
        if (not isinstance(snapshot, dict) or snapshot.get("version") != 1
                or snapshot.get("lease_token") != str(job.lease_token)
                or not isinstance(snapshot.get("text"), str)
                or len(snapshot["text"]) > PREVIEW_LIMIT):
            return result
        phase, percent = snapshot.get("stage"), snapshot.get("percent")
        if youtube_import:
            if phase not in {"recording", "live_transcribing", "preview_interrupted"} or "percent" not in snapshot or percent is not None:
                return result
        elif phase not in {"preparing", "speakers", "transcribing", "finalizing"} or type(percent) is not int or not 0 <= percent <= 99:
            return result
        result.update(stage=snapshot["stage"], label=STAGES[snapshot["stage"]],
                      percent=snapshot["percent"], updated_at=snapshot.get("updated_at"))
        if include_text:
            result.update(text=snapshot["text"], truncated=bool(snapshot.get("truncated")))
    except (OSError, ValueError, UnicodeError):
        # Missing previews (including workers from an older version) must never
        # prevent the normal status endpoint or completed transcript from working.
        pass
    return result
