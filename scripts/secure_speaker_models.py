# SPDX-License-Identifier: AGPL-3.0-only
"""Build-time adapter and runtime checks for noScribe's bundled pyannote pipeline."""
import hashlib
import os
from pathlib import Path

# Independent of the writable Whisper cache. Review with every noScribe update.
MODEL_DIR = Path("/opt/noscribe/pyannote")
SHA256 = {
    "config.yaml": "5ce2bfa9a938dc132cec1172592d65173cbb8f444ea1e4133f10f9391de155be",
    "segmentation/pytorch_model.bin": "7ad24338d844fb95985486eb1a464e32d229f6d7a03c9abe60f978bacf3f816e",
    "embedding/pytorch_model.bin": "6f10ff60898a1d185fa22e1d11e0bfa8a92efec811f11bca48cb8cafebefd929",
    "plda/xvec_transform.npz": "325f1ce8e48f7e55e9c8aa47e05d2766b7c48c4b25b8de8dd751e7a4cc5fbe8f",
    "plda/plda.npz": "9b77bcd840692710dd3496f62ecfeed8d8e5f002fd991b785079b244eab7d255",
}


def verify_models():
    for name, expected in SHA256.items():
        path = MODEL_DIR / name
        if path.resolve(strict=True) != path or not path.is_file():
            raise RuntimeError(f"Unexpected speaker model path: {name}")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise RuntimeError(f"Speaker model integrity check failed: {name}")


def load_pipeline(pipeline_class):
    # Called in the dedicated diarization child, inside noScribe's SpeechBrain guard.
    if os.environ.get("TORCH_FORCE_WEIGHTS_ONLY_LOAD") != "1":
        raise RuntimeError("Restricted checkpoint loading is required")
    verify_models()
    from pyannote.audio.core.task import Problem, Resolution, Specifications
    from torch.serialization import safe_globals

    with safe_globals([Problem, Resolution, Specifications]):
        return pipeline_class.from_pretrained(MODEL_DIR)


def install_adapter(worker):
    # Upstream resolves a namespace package into a temporary directory. Use the
    # immutable, checked image assets instead. Abort if the pinned call site changes.
    original = """        with impres.as_file(impres.files("pyannote")) as mypath, hide_speechbrain():
            pipeline = Pipeline.from_pretrained(mypath)"""
    replacement = """        # Modified by Audio-zu-Text on 2026-12-14: verify bundled models before loading.
        from noScribe.secure_speaker_models import load_pipeline
        with hide_speechbrain():
            pipeline = load_pipeline(Pipeline)"""
    source = worker.read_text(encoding="utf-8")
    if source.count(original) != 1:
        raise RuntimeError("Review the noScribe speaker loader before updating")
    worker.write_text(source.replace(original, replacement), encoding="utf-8")


if __name__ == "__main__":
    verify_models()
    install_adapter(Path(__file__).with_name("pyannote_mp_worker.py"))
