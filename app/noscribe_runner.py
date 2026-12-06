# SPDX-License-Identifier: AGPL-3.0-only
"""Instrument the pinned noScribe headless app without modifying its transcript."""
import argparse
import logging
import multiprocessing
import sys
from pathlib import Path

from .progress import ProgressWriter
from .storage import write_inference_wav

logger = logging.getLogger(__name__)


def progress_app(base, reporter):
    class LiveApp(base):
        _capture_segment = False

        def _publish(self, *, force=False):
            try:
                reporter.write(force=force)
            except OSError:
                logger.warning("Live preview could not be saved", exc_info=True)

        def set_progress(self, step, value, speaker_detection="none"):
            try:
                reporter.set_progress(step, value, speaker_detection)
            except OSError:
                logger.warning("Live progress could not be saved", exc_info=True)

        def log(self, txt="", tags=None, where="both", link="", tb=""):
            # Only capture transcript output inside the segment callback; never
            # expose operational logs, paths or model messages as transcript text.
            if self._capture_segment and where != "file":
                reporter.append(txt)
            return super().log(txt, tags or [], where, link, tb)

        def _run_diarize_subprocess(self, audio, job):
            reporter.stage = "speakers"
            self._publish(force=True)
            return super()._run_diarize_subprocess(audio, job)

        def _run_whisper_subprocess_stream(self, audio, job, on_segment):
            reporter.text, reporter.truncated = "", False
            self.set_progress(3, 0, job.speaker_detection)
            self._publish(force=True)

            def segment_ready(segment):
                self._capture_segment = True
                try:
                    on_segment(segment)
                finally:
                    self._capture_segment = False
                self._publish(force=True)

            result = super()._run_whisper_subprocess_stream(audio, job, segment_ready)
            reporter.stage = "finalizing"
            self._publish(force=True)
            return result

    return LiveApp


def main():
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--progress-token", required=True)
    options, arguments = parser.parse_known_args()
    # The remaining CLI is passed unchanged to noScribe, including model and
    # speaker options. The output path is its second positional argument.
    reporter = ProgressWriter(Path(arguments[1]).parent / "progress.json", options.progress_token)
    try:
        reporter.write(force=True)
    except OSError:
        logger.warning("Live preview could not be initialized", exc_info=True)
    normalized = Path(arguments[1]).parent / "inference.wav"
    try:
        write_inference_wav(Path(arguments[0]), normalized)
        from noScribe import main as noscribe
        noscribe.HeadlessApp = progress_app(noscribe.HeadlessApp, reporter)
        sys.argv = [sys.argv[0], str(normalized), *arguments[1:]]
        noscribe.noScribeMain()
    finally:
        normalized.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
