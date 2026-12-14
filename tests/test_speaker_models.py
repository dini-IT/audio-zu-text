# SPDX-License-Identifier: AGPL-3.0-only
import hashlib
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "secure_speaker_models", Path(__file__).parents[1] / "scripts/secure_speaker_models.py"
)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    root = tmp_path / "pyannote"
    hashes = {}
    for name in guard.SHA256:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    monkeypatch.setattr(guard, "MODEL_DIR", root)
    monkeypatch.setattr(guard, "SHA256", hashes)
    monkeypatch.setenv("TORCH_FORCE_WEIGHTS_ONLY_LOAD", "1")
    guard.verify_models()
    return root


@pytest.mark.parametrize("name", guard.SHA256)
def test_model_changes_are_rejected_before_loading(bundle, name):
    (bundle / name).write_bytes(b"changed")
    with pytest.raises(RuntimeError, match="integrity"):
        guard.load_pipeline(None)


def test_symlink_to_identical_bytes_is_rejected(bundle, tmp_path):
    source = bundle / "config.yaml"
    moved = source.rename(tmp_path / "copy")
    source.symlink_to(moved)
    with pytest.raises(RuntimeError, match="path"):
        guard.verify_models()


def test_missing_model_is_rejected(bundle):
    (bundle / "embedding/pytorch_model.bin").unlink()
    with pytest.raises(FileNotFoundError):
        guard.load_pipeline(None)


def test_checkpoint_restriction_cannot_be_disabled(bundle, monkeypatch):
    monkeypatch.setenv("TORCH_FORCE_WEIGHTS_ONLY_LOAD", "0")
    with pytest.raises(RuntimeError, match="Restricted"):
        guard.load_pipeline(None)


def test_unknown_noscribe_source_stops_build(tmp_path):
    source = tmp_path / "worker.py"
    source.write_text("pipeline = other_loader()")
    with pytest.raises(RuntimeError, match="Review"):
        guard.install_adapter(source)
