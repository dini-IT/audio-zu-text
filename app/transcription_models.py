# SPDX-License-Identifier: AGPL-3.0-only
"""Supported transcription presets, shared by tools and model preparation."""

DEFAULT_MODEL = "large-v3-turbo"
MODEL_REPOSITORIES = {
    "large-v3-turbo": "dropbox-dash/faster-whisper-large-v3-turbo",
    "small": "Systran/faster-whisper-small",
}

# Reviewed model revisions for the first beta; no floating downloads for defaults.
MODEL_REVISIONS = {
    'dropbox-dash/faster-whisper-large-v3-turbo': '0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf',
    'Systran/faster-whisper-small': '536b0662742c02347bc0e980a01041f333bce120',
}
