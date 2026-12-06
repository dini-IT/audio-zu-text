# SPDX-License-Identifier: AGPL-3.0-only
import json
import math
import struct
import subprocess
from pathlib import Path
from uuid import UUID

ALLOWED_EXTENSIONS = {".m4a", ".mp3", ".wav", ".ogg", ".opus", ".aac", ".flac", ".amr", ".mp4", ".3gp", ".webm"}


def job_dir(settings, job_id):
    # Always derive paths from a UUID, never from an uploaded filename.
    return settings.data_dir / "recordings" / str(UUID(str(job_id)))


MEDIA_READER = Path("/opt/media-reader")
SAMPLE_RATE = 16000
# 24 h of mono PCM16 fits in both the WAV/RIFF length fields and the file limit.
MAX_PCM_BYTES = 24 * 3600 * SAMPLE_RATE * 2


def media_command(program, arguments, *, timeout, streaming=False):
    protocol = "pipe" if streaming else "fd"
    formats = "aac,amr,flac,matroska,mov,mp3,ogg,wav" + (",mpegts" if streaming else "")
    return ["/usr/bin/prlimit", "--as=1073741824", f"--cpu={timeout}",
            f"--fsize={MAX_PCM_BYTES + 44}", "--", str(MEDIA_READER / program),
            "-v", "error", "-max_alloc", "67108864", "-format_whitelist", formats,
            "-protocol_whitelist", protocol, "-i", "pipe:0" if streaming else "fd:", *arguments]


def read_media(program, path, arguments, *, output, timeout):
    # A seekable inherited descriptor keeps the original path out of the demuxer.
    command = media_command(program, arguments, timeout=timeout)
    try:
        with path.open("rb") as source:
            return subprocess.run(command, stdin=source, stdout=output, stderr=subprocess.DEVNULL,
                                  cwd="/", env={"LC_ALL": "C"}, timeout=timeout, check=True)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Die Datei konnte nicht als Audio gelesen werden. Bitte exportiere sie erneut.") from exc


PCM_OUTPUT = ["-map", "0:a:0", "-map_metadata", "-1", "-ac", "1", "-ar", str(SAMPLE_RATE),
              "-c:a", "pcm_s16le", "-f", "s16le"]


def probe_audio(path: Path):
    result = read_media("ffprobe", path, ["-select_streams", "a:0", "-show_entries",
                        "stream=codec_type,duration:format=duration", "-of", "json"],
                        output=subprocess.PIPE, timeout=30)
    info = json.loads(result.stdout)
    streams = info.get("streams", [])
    if not streams:
        raise ValueError("Die Datei enthält keine lesbare Audiospur.")
    duration = info.get("format", {}).get("duration") or streams[0].get("duration")
    if duration is None:
        # Some AMR recordings have no duration field. Count decoded time without
        # retaining PCM. Only the small progress report goes to standard output.
        progress = read_media("ffmpeg", path, ["-progress", "pipe:1", "-nostats", *PCM_OUTPUT, "pipe:2"],
                              output=subprocess.PIPE, timeout=30).stdout
        report = dict(line.split(b"=", 1) for line in progress.splitlines() if b"=" in line)
        byte_count = report.get(b"total_size", b"")
        seconds = int(byte_count) / (2 * SAMPLE_RATE) if byte_count.isdigit() else 0
    else:
        seconds = float(duration)
    if not math.isfinite(seconds) or seconds <= 0 or seconds > MAX_PCM_BYTES / (2 * SAMPLE_RATE):
        raise ValueError("Die Aufnahme ist leer, dauert länger als 24 Stunden oder hat keine lesbare Dauer.")
    return seconds


def write_inference_wav(original, destination):
    """Only samples from the first audio stream cross into the inference runtime."""
    with destination.open("xb", buffering=0) as audio:
        audio.write(bytes(44))
        read_media("ffmpeg", original, [*PCM_OUTPUT, "pipe:1"],
                   output=audio, timeout=600)
        size = audio.tell() - 44
        if not 0 < size <= MAX_PCM_BYTES or size % 2:
            raise ValueError("Die Aufnahme enthält keine gültige PCM-Audiospur.")
        audio.seek(0)
        # RIFF with exactly a PCM format chunk and a sample data chunk.
        audio.write(struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + size, b"WAVE",
                                b"fmt ", 16, 1, 1, SAMPLE_RATE, SAMPLE_RATE * 2, 2, 16, b"data", size))
