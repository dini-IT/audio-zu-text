# SPDX-License-Identifier: AGPL-3.0-only
import os
import signal
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path


class TranscriptionError(Exception):
    pass


def command_for(job, original, output):
    return [sys.executable, "-u", "-m", "app.noscribe_runner", str(original), str(output),
            "--no-gui", "--language", job.language, "--model", job.model,
            "--speaker-detection", job.speakers, "--timestamps", "--pause", "none",
            "--no-disfluencies", "--no-overlapping", "--progress-token", str(job.lease_token)]


def run_process(command, log_path, tick, stop_event, timeout):
    """Keep leases alive even while a child downloads a model or emits no output."""
    start = time.monotonic()
    with Path(log_path).open("w", encoding="utf-8") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            while True:
                tick()
                if stop_event.is_set():
                    raise TranscriptionError("Der Worker wurde beendet. Du kannst die Aufnahme erneut starten.")
                if time.monotonic() - start > timeout:
                    raise TranscriptionError("Die maximale Bearbeitungszeit wurde überschritten. Bitte prüfe das Protokoll.")
                try:
                    return process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            # noScribe creates its own child processes. Reap the entire group.
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()


class TranscriptParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_body = False
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.in_body = True
        if tag in {"style", "script"}:
            self.hidden += 1
        if self.in_body and tag in {"p", "div", "br", "h1", "h2", "li"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "body":
            self.in_body = False
        if tag in {"style", "script"}:
            self.hidden = max(0, self.hidden - 1)
        if self.in_body and tag in {"p", "div", "h1", "h2", "li"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_body and not self.hidden:
            self.parts.append(data)


def transcript_text(path):
    parser = TranscriptParser()
    parser.feed(path.read_text(encoding="utf-8"))
    return "\n\n".join(line.strip() for line in "".join(parser.parts).splitlines() if line.strip()) + "\n"

