# SPDX-License-Identifier: AGPL-3.0-only
"""User-facing setup values; never expose the Entra client secret."""
from flask import Blueprint, render_template

from .auth import dependencies
from .m365_auth import load_config

bp = Blueprint("mcp_settings", __name__, url_prefix="/settings/mcp")


@bp.get("")
def index():
    settings, sessions = dependencies()
    config = load_config(settings, sessions)
    return render_template("mcp_settings.html", mcp_url=settings.base_url + "/mcp",
        tenant_id=config.tenant_id, application_id=config.client_id,
        file_hosts=settings.mcp_file_hosts)
