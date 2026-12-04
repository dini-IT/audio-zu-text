# SPDX-License-Identifier: AGPL-3.0-only
"""Compatibility entry point for UI and REST uploads."""
from .services import LANGUAGES, SPEAKERS, JobService


def save_upload(settings, sessions, owner_id, file, language="auto", speakers="none", **extra):
    return JobService(settings, sessions, owner_id).upload(file, language, speakers, **extra)
