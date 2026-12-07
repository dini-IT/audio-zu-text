# SPDX-License-Identifier: AGPL-3.0-only
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from sqlalchemy import func, or_, select

from .accounts import revoke_credentials, tenant_accounts, withdraw_access
from .auth import require_admin
from .models import LocalCredential, AuditEvent, Job, User, utcnow

bp = Blueprint('admin', __name__, url_prefix='/admin')
USERS_PER_PAGE = 25


def installation_accounts(actor):
    if current_app.extensions['settings'].auth_mode == 'local':
        return select(User).join(LocalCredential, LocalCredential.user_id == User.id)
    return tenant_accounts(actor.entra.tenant_id)


@bp.get('')
@bp.get('/')
@bp.get('/users')
def index():
    actor = require_admin()
    accounts = installation_accounts(actor)
    search = request.args.get('q', '').strip()[:255]
    filtered = accounts
    if search:
        filtered = accounts.where(or_(User.display_name.icontains(search, autoescape=True),
                                      User.username.icontains(search, autoescape=True)))
    with current_app.extensions['sessions']() as db:
        count = db.scalar(select(func.count()).select_from(filtered.subquery()))
        pages = max(1, (count + USERS_PER_PAGE - 1) // USERS_PER_PAGE)
        page = min(pages, max(1, request.args.get('page', 1, type=int)))
        users = db.scalars(filtered.order_by(func.lower(User.display_name), func.lower(User.username), User.id)
                           .offset((page - 1) * USERS_PER_PAGE).limit(USERS_PER_PAGE)).all()
        listing = dict(users=users, count=count, pages=pages, page=page, search=search)
        if current_app.extensions['settings'].auth_mode == 'local':
            return render_template('local_admin.html', **listing)
        legacy_count = db.scalar(select(func.count()).select_from(Job).where(
            Job.owner_id.is_(None), Job.legacy_unassigned.is_(True), Job.source == 'local'))
        events = db.scalars(select(AuditEvent).where(AuditEvent.actor_id.in_(accounts.with_only_columns(User.id)))
                           .order_by(AuditEvent.created_at.desc(), AuditEvent.id).limit(20)).all()
        ids = {user_id for event in events for user_id in (event.actor_id, event.target_id)}
        names = dict(db.execute(accounts.with_only_columns(User.id, User.display_name).where(User.id.in_(ids))).all())
    return render_template('admin.html', **listing, legacy_count=legacy_count, events=events, names=names)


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
        user = db.scalar(installation_accounts(actor).where(User.id == user_id).with_for_update(of=User))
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
    return redirect(url_for('admin.index', q=request.form.get('q') or None,
                            page=request.form.get('page', type=int) or None), code=303)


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
