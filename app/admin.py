# SPDX-License-Identifier: AGPL-3.0-only
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from sqlalchemy import func, select

from .accounts import revoke_credentials, tenant_accounts, withdraw_access
from .auth import require_admin
from .models import LocalCredential, AuditEvent, Job, User, utcnow

bp = Blueprint('admin', __name__, url_prefix='/admin')


@bp.get('')
@bp.get('/')
def index():
    actor = require_admin()
    with current_app.extensions['sessions']() as db:
        if current_app.extensions["settings"].auth_mode == "local":
            users = db.scalars(select(User).join(LocalCredential, LocalCredential.user_id == User.id)
                               .order_by(User.created_at)).all()
            return render_template("local_admin.html", users=users)
        users = db.scalars(tenant_accounts(actor.entra.tenant_id).order_by(User.created_at)).all()
        legacy_count = db.scalar(select(func.count()).select_from(Job).where(
            Job.owner_id.is_(None), Job.legacy_unassigned.is_(True), Job.source == 'local'))
        events = db.scalars(select(AuditEvent).where(AuditEvent.actor_id.in_([u.id for u in users]))
                           .order_by(AuditEvent.created_at.desc()).limit(20)).all()
    return render_template('admin.html', users=users, legacy_count=legacy_count, events=events)


@bp.post('/users/<uuid:user_id>/access')
def access(user_id):
    actor = require_admin()
    if user_id == actor.id:
        abort(400, description='Du kannst deinen eigenen Zugang hier nicht sperren.')
    active = request.form.get('active')
    if active not in {'true', 'false'}:
        abort(400)
    with current_app.extensions['sessions'].begin() as db:
        if current_app.extensions["settings"].auth_mode == "local":
            from .local_auth import recent_factor
            recent_factor(db, actor)
            query = select(User).join(LocalCredential, LocalCredential.user_id == User.id)
        else:
            query = tenant_accounts(actor.entra.tenant_id)
        user = db.scalar(query.where(User.id == user_id).with_for_update(of=User))
        if not user:
            abort(404)
        enable = active == 'true'
        if enable and not user.active:
            revoke_credentials(db, user, utcnow())
        elif not enable:
            withdraw_access(db, user, utcnow())
        user.active = enable
        db.add(AuditEvent(actor_id=actor.id, target_id=user.id,
                         action='access_enabled' if user.active else 'access_disabled'))
    flash('Benutzerzugang aktualisiert. Die bisherigen Sitzungen wurden beendet.', 'success')
    return redirect(url_for('admin.index'), code=303)


@bp.post('/legacy/claim')
def claim_legacy():
    actor = require_admin()
    if request.form.get('confirm') != 'assign-to-me':
        abort(400, description='Bitte bestätige die Zuordnung der Bestandsaufnahmen zu deinem Konto.')
    count = request.form.get('count', type=int)
    with current_app.extensions['sessions'].begin() as db:
        jobs = db.scalars(select(Job).where(Job.owner_id.is_(None), Job.legacy_unassigned.is_(True),
                                           Job.source == 'local').with_for_update()).all()
        if not jobs or len(jobs) != count:
            abort(409, description='Die Zahl der nicht zugeordneten Aufnahmen hat sich geändert. Bitte lade die Seite neu.')
        for job in jobs:
            job.owner_id, job.legacy_unassigned = actor.id, False
        db.add(AuditEvent(actor_id=actor.id, target_id=actor.id, action='legacy_assigned', affected_count=len(jobs)))
    flash(f'{len(jobs)} Bestandsaufnahmen wurden deinem Konto zugeordnet.', 'success')
    return redirect(url_for('index'), code=303)
