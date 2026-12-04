# SPDX-License-Identifier: AGPL-3.0-only
"""Public API reference. Application data still requires bearer authentication."""
import json
from pathlib import Path

from flask import Blueprint, current_app, jsonify, render_template

bp = Blueprint("api_docs", __name__, url_prefix="/api")


def specification_data():
    spec = json.loads(Path(__file__).with_name("openapi.json").read_text(encoding="utf-8"))
    spec['info']['title'] = current_app.extensions['settings'].branding.name + ' API'
    spec["servers"] = [{"url": current_app.extensions["settings"].base_url + "/api/v1"}]
    return spec


@bp.get("", strict_slashes=False)
def index():
    return render_template("api_docs.html")


@bp.get("/openapi.json")
def specification():
    return jsonify(specification_data())
