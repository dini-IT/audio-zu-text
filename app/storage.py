# SPDX-License-Identifier: AGPL-3.0-only
import json
import math
import subprocess
from pathlib import Path
from uuid import UUID

ALLOWED_EXTENSIONS = {".m4a", ".mp3", ".wav", ".ogg", ".opus", ".aac", ".flac", ".amr", ".mp4", ".3gp", ".webm"}


def job_dir(settings, job_id):
    # Always derive paths from a UUID, never from an uploaded filename.
    return settings.data_dir / "recordings" / str(UUID(str(job_id)))


def probe_audio(path: Path):
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe", "-show_entries",
             "stream=codec_type,duration:format=duration", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=30, check=True,
        )
        info = json.loads(result.stdout)
        streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
        if not streams:
            raise ValueError("Die Datei enthält keine lesbare Audiospur.")
        duration = info.get("format", {}).get("duration") or streams[0].get("duration", 0)
        seconds = float(duration)
        if not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("Die Aufnahme ist leer oder ihre Dauer lässt sich nicht bestimmen.")
        return seconds
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        raise ValueError("Die Datei konnte nicht als Audio gelesen werden. Bitte exportiere sie erneut.") from exc

