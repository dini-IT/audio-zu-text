# SPDX-License-Identifier: AGPL-3.0-only
"""Offer the project sources embedded in this exact container build."""
from pathlib import Path

from flask import Blueprint, abort, send_file

bp = Blueprint('source', __name__)
SOURCE_ARCHIVE = Path('/usr/share/doc/audio-zu-text/source.tar.gz')


@bp.get('/source')
def download():
    if not SOURCE_ARCHIVE.is_file():
        abort(503, description='Das Quellcodearchiv fehlt. Bitte informiere den Betreiber.')
    return send_file(SOURCE_ARCHIVE, mimetype='application/gzip', as_attachment=True,
                     download_name='audio-zu-text-source.tar.gz', conditional=True, max_age=0)
