# SPDX-License-Identifier: AGPL-3.0-only
"""Isolated worker subprocess. The worker owns the process group and its deadline."""
import argparse
import json
import os
import subprocess
import sys
import time
import wave
from itertools import chain
from pathlib import Path

from .progress import ProgressWriter, SNAPSHOT_LIMIT
from .youtube import video_id

RATE = 16_000
SAMPLE_BYTES = 2
# PCM written by wave with the standard 16-byte format chunk.
WAV_HEADER_BYTES = 44
WINDOW_BYTES = 20 * RATE * SAMPLE_BYTES
FORMAT = "bestaudio[protocol=https]/bestaudio[protocol^=m3u8]/worst[protocol^=m3u8][acodec!=none]/worst[protocol=https][acodec!=none]"


class CaptureError(Exception):
    pass


def downloader(url, metadata):
    canonical = f"https://www.youtube.com/watch?v={video_id(url)}"
    return [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-plugin-dirs",
            "--no-cache-dir", "--no-playlist", "--use-extractors", "youtube", "--quiet",
            "--no-warnings", "--socket-timeout", "30", "--abort-on-unavailable-fragments",
            "--no-simulate", "--print-to-file", "before_dl:%(.{id,title,is_live,live_status,duration})j",
            str(metadata), "--format", FORMAT, "-o", "-", "--", canonical]


def decoder():
    return ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
            "-protocol_whitelist", "pipe", "-i", "pipe:0", "-map", "0:a:0",
            "-vn", "-ar", str(RATE), "-ac", "1", "-f", "s16le", "pipe:1"]


def stop(child):
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(timeout=3)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def transcribe_windows(path, writer, recognize, window_bytes=WINDOW_BYTES):
    # The capture writes and flushes whole PCM blocks. Read only complete windows.
    # When recognition lags, unread audio stays in the same WAV file on disk.
    with path.open("rb", buffering=0) as source:
        source.seek(WAV_HEADER_BYTES)
        while True:
            if os.fstat(source.fileno()).st_size - source.tell() < window_bytes:
                time.sleep(.25)
                continue
            for text in recognize(source.read(window_bytes)):
                if text.strip():
                    writer.append(text.strip() + "\n")
                    writer.write(force=True)


def preview_command(args):
    return [sys.executable, "-m", "app.youtube_capture", args.url, str(args.attempt), str(args.lease),
            args.mode, args.language, args.model, str(args.limit), "--preview"]


def live_preview(args):
    import numpy as np
    from faster_whisper import WhisperModel

    directory = Path(os.environ.get("XDG_CONFIG_HOME", "/models/config")) / "noScribe" / "whisper_models"
    model = WhisperModel(str(directory / args.model), device="cpu", compute_type="int8",
                         local_files_only=True, cpu_threads=int(os.environ.get("OMP_NUM_THREADS", "4")))

    def recognize(chunk):
        pcm = np.frombuffer(chunk, dtype="<i2").astype(np.float32) / 32768
        segments, _ = model.transcribe(pcm, language=None if args.language == "auto" else args.language,
                                       vad_filter=True, condition_on_previous_text=False)
        return (segment.text for segment in segments)

    progress = ProgressWriter(args.attempt / "progress.json", args.lease)
    progress.stage, progress.percent = "live_transcribing", None
    transcribe_windows(args.attempt / "source.part", progress, recognize)


def preview_interrupted(progress):
    # The recorder continues even if the optional recognizer runs out of resources.
    # It is the only writer once the preview child has exited.
    try:
        with progress.path.open("rb") as previous:
            snapshot = json.loads(previous.read(SNAPSHOT_LIMIT))
        if snapshot["lease_token"] == progress.lease_token:
            progress.append(snapshot["text"])
            progress.truncated = snapshot["truncated"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    progress.stage = "preview_interrupted"
    progress.write(force=True)


def capture(args):
    metadata = args.attempt / "youtube.json"
    source = audio = preview = None
    try:
        source = subprocess.Popen(downloader(args.url, metadata), stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL)
        audio = subprocess.Popen(decoder(), stdin=source.stdout, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL)
        source.stdout.close()
        unavailable = ("YouTube konnte keine vollständige Tonspur liefern. Prüfe, ob der Beitrag ohne "
                       "Anmeldung abspielbar ist und der Stream bereits begonnen hat.")
        blocks = iter(lambda: audio.stdout.read(32 * 1024), b"")
        first = next(blocks, None)
        if first is None:
            raise CaptureError(unavailable)
        info = json.loads(metadata.read_text())
        if info.get("id") != video_id(args.url):
            raise CaptureError("YouTube hat den gewählten Beitrag nicht geliefert.")
        limit = min(args.limit, 2 ** 32 - 1) - WAV_HEADER_BYTES
        too_large = "Die Tonspur überschreitet die zulässige Aufnahmegrösse."
        if not info.get("is_live") and (info.get("duration") or 0) * RATE * SAMPLE_BYTES > limit:
            raise CaptureError(too_large)
        if info.get("is_live"):
            progress = ProgressWriter(args.attempt / "progress.json", args.lease)
            progress.stage = "live_transcribing" if args.mode == "youtube_live" else "recording"
            progress.percent = None
            progress.write(force=True)

        size = 0
        with (args.attempt / "source.part").open("wb", buffering=0) as output, wave.open(output, "wb") as wav:
            wav.setparams((1, SAMPLE_BYTES, RATE, 0, "NONE", "not compressed"))
            if info.get("is_live") and args.mode == "youtube_live":
                try:
                    preview = subprocess.Popen(preview_command(args), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except OSError:
                    preview_interrupted(progress)
            for chunk in chain((first,), blocks):
                size += len(chunk)
                if size > limit:
                    raise CaptureError(too_large)
                wav.writeframesraw(chunk)
                if preview is not None and preview.poll() is not None:
                    preview_interrupted(progress)
                    preview = None
        if audio.wait() or source.wait():
            raise CaptureError(unavailable)
        duration = info.get("duration") or 0
        if not info.get("is_live") and size / (RATE * SAMPLE_BYTES) + max(3, duration * .005) < duration:
            raise CaptureError("Die übertragene Tonspur ist unvollständig. Bitte versuche es erneut.")
    finally:
        for child in (preview, audio, source):
            stop(child)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("attempt", type=Path)
    parser.add_argument("lease")
    parser.add_argument("mode", choices=("youtube", "youtube_live"))
    parser.add_argument("language")
    parser.add_argument("model")
    parser.add_argument("limit", type=int)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.preview:
        live_preview(args)
        return
    try:
        capture(args)
    except CaptureError as exc:
        print(exc, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
