# SPDX-License-Identifier: AGPL-3.0-only
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from sqlalchemy import select

from .auth import current_user, require_admin
from .models import AuditEvent, RetentionSettings, User
from .retention import effective_days, parse_days

bp = Blueprint("retention_settings", __name__, url_prefix="/settings/retention")


@bp.get("")
def index():
    actor = current_user()
    with current_app.extensions["sessions"]() as db:
        personal = db.get(User, actor.id).retention_days
        central = db.scalar(select(RetentionSettings.days).where(RetentionSettings.id == 1))
    return render_template("retention_settings.html", personal=personal, central=central,
                           effective=effective_days(personal, central))


def save(central=False):
    actor = require_admin() if central else current_user()
    try:
        days = parse_days(request.form.get("days", ""))
    except ValueError as exc:
        abort(400, description=str(exc))
    with current_app.extensions["sessions"].begin() as db:
        target = db.scalar(select(RetentionSettings).where(RetentionSettings.id == 1).with_for_update()) if central else db.scalar(
            select(User).where(User.id == actor.id).with_for_update())
        previous = target.days if central else target.retention_days
        if days != previous:
            if days is not None and request.form.get("confirm") != "delete-expired":
                abort(400, description="Bitte die automatische endgültige Löschung abgelaufener Aufnahmen bestätigen.")
            if central:
                target.days = days
            else:
                target.retention_days = days
            db.add(AuditEvent(actor_id=actor.id, target_id=actor.id,
                             action="retention_global_changed" if central else "retention_personal_changed"))
    flash("Aufbewahrungsfrist gespeichert.", "success")
    return redirect(url_for("retention_settings.index"), code=303)


@bp.post("/personal")
def personal():
    return save()


@bp.post("/global")
def global_policy():
    return save(central=True)
