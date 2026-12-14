# SPDX-License-Identifier: AGPL-3.0-only
"""Prepare both selectable Whisper models in the persistent volume."""
import json
import os
import shutil
from pathlib import Path

from .config import Settings
from .transcription_models import MODEL_REPOSITORIES, MODEL_REVISIONS


def model_ready(destination):
    required = ["model.bin", "config.json", "tokenizer.json"]
    return (all((destination / name).is_file() for name in required)
            and any((destination / name).is_file() for name in ("vocabulary.txt", "vocabulary.json")))


def ensure_model(destination, repository, download):
    marker = destination / ".download-complete.json"
    revision = MODEL_REVISIONS.get(repository)
    try:
        cached = json.loads(marker.read_text())
    except (OSError, ValueError):
        cached = {}
    if not isinstance(cached, dict):
        cached = {}
    if (cached.get('repository') == repository and cached.get('revision') == revision
            and cached.get('notices_downloaded') and model_ready(destination)):
        print(f"Modell {destination.name} ist bereits vorhanden.", flush=True)
        return
    print(f"Lade {repository} nach {destination}", flush=True)
    download(repo_id=repository, revision=revision, local_dir=str(destination),
             allow_patterns=["model.bin", "config.json", "tokenizer.json", "vocabulary.*", "preprocessor_config.json",
                             'README*', 'LICENSE*', 'NOTICE*', 'COPYING*'])
    if not model_ready(destination):
        raise RuntimeError(f"Das Modell {destination.name} ist unvollständig.")
    if revision:
        notices = Path(__file__).parent / 'model_licenses'
        shutil.copyfile(notices / 'whisper-LICENSE.txt', destination / 'LICENSE-whisper.txt')
    marker.write_text(json.dumps({'repository': repository, 'revision': revision, 'notices_downloaded': True}))


def prepare_config():
    config_dir = Path(os.environ.get("XDG_CONFIG_HOME", "/models/config")) / "noScribe"
    config_dir.mkdir(parents=True, exist_ok=True)
    # JSON is valid YAML. noScribe reads these CPU settings at CLI startup.
    (config_dir / "config.yml").write_text(json.dumps({
        "locale": "en", "force_whisper_cpu": "true", "force_pyannote_cpu": "true",
        "whisper_compute_type": "int8", "threads": int(os.environ.get("OMP_NUM_THREADS", "4")),
        "auto_save": "False", "check_for_update": "False",
    }))
    return config_dir


def main():
    from huggingface_hub import snapshot_download

    settings = Settings.from_env()
    config_dir = prepare_config()
    repositories = dict(MODEL_REPOSITORIES)
    override = os.environ.get("NOSCRIBE_MODEL_REPO", "").strip()
    if override:
        repositories[settings.model] = override
    if settings.model not in repositories:
        raise ValueError("Für dieses Standardmodell muss NOSCRIBE_MODEL_REPO gesetzt sein.")
    for model, repository in repositories.items():
        ensure_model(config_dir / "whisper_models" / model, repository, snapshot_download)
    print("Sprachmodelle bereit.", flush=True)


if __name__ == "__main__":
    main()
