# SPDX-License-Identifier: AGPL-3.0-only
"""Resolve an Entra login to its stable owner and apply confirmed access changes."""
from datetime import timedelta

from sqlalchemy import delete, func, select, update

from .models import ApiToken, BrowserSession, EntraIdentity, EntraLoginDenial, Job, M365Connection, User, WebhookDelivery, utcnow


LOGIN_FLOW_SECONDS = 600


def tenant_accounts(tenant):
    return select(User).join(User.entra).where(EntraIdentity.tenant_id == tenant)


def revoke_credentials(db, user, now, *, keep_session=None):
    user.access_reset_at = now
    obsolete = delete(BrowserSession).where(BrowserSession.user_id == user.id)
    if keep_session:
        obsolete = obsolete.where(BrowserSession.id != keep_session)
    db.execute(obsolete)
    db.execute(update(ApiToken).where(ApiToken.owner_id == user.id, ApiToken.revoked_at.is_(None)).values(revoked_at=now))
    db.execute(update(M365Connection).where(M365Connection.owner_id == user.id).values(cache_ciphertext=None))


def invalidate_entra_configuration(db):
    now = utcnow()
    db.execute(update(User).where(User.entra.has()).values(access_reset_at=now))
    db.execute(update(ApiToken).where(ApiToken.revoked_at.is_(None)).values(revoked_at=now))
    db.execute(delete(BrowserSession))
    db.execute(update(M365Connection).values(cache_ciphertext=None))


def withdraw_access(db, user, now):
    """Caller holds the account row lock. Outstanding grants cannot revive on unblock."""
    revoke_credentials(db, user, now)
    # A worker may acknowledge cancellation after access has already been restored.
    # Remove the delivery target now so that this acknowledgement cannot queue a new webhook.
    db.execute(update(Job).where(Job.owner_id == user.id, Job.status.in_(("queued", "running", "importing", "cancelling")))
               .values(webhook_url_ciphertext=None, webhook_secret_ciphertext=None))
    db.execute(update(Job).where(Job.owner_id == user.id, Job.status == "queued")
               .values(status="cancelled", finished_at=now, remote_url_ciphertext=None))
    db.execute(update(Job).where(Job.owner_id == user.id, Job.status.in_(("running", "importing")))
               .values(status="cancelling"))
    db.execute(update(WebhookDelivery).where(WebhookDelivery.status == "pending",
               WebhookDelivery.job_id.in_(select(Job.id).where(Job.owner_id == user.id))).values(status="cancelled"))


def apply_entra_login(db, tenant, object_id, role, started_at, claims):
    # Serialize initial registration even when there is no account row to lock yet.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"{tenant}/{object_id}", 0))))
    account = db.scalar(tenant_accounts(tenant).where(EntraIdentity.object_id == object_id).with_for_update(of=User))
    now = utcnow()
    if account is None:
        # No account is created for an unassigned identity. Remember the denial
        # only for the lifetime of potentially outstanding authorisation flows.
        db.execute(delete(EntraLoginDenial).where(EntraLoginDenial.denied_at < now - timedelta(seconds=LOGIN_FLOW_SECONDS)))
        denial = db.get(EntraLoginDenial, (tenant, object_id))
        if not role:
            if denial is None:
                db.add(EntraLoginDenial(tenant_id=tenant, object_id=object_id, denied_at=now))
            else:
                denial.denied_at = now
            return None
        if denial and started_at <= denial.denied_at.timestamp():
            return None
        account = User(entra=EntraIdentity(tenant_id=tenant, object_id=object_id), active=True)
        if denial:
            account.access_reset_at = denial.denied_at
            db.delete(denial)
        db.add(account)
    identity = account.entra
    if not role:
        if not identity.revoked:
            withdraw_access(db, account, now)
        identity.revoked = True
        identity.role_restricted_at = now
        return None
    if not account.active:
        return None
    cutoffs = (account.access_reset_at, identity.role_restricted_at)
    if any(cutoff and started_at <= cutoff.timestamp() for cutoff in cutoffs):
        return None
    if role == "admin" and account.role == "user" and account.last_login_at and started_at <= account.last_login_at.timestamp():
        return None
    if account.role == "admin" and role == "user":
        identity.role_restricted_at = now
    if identity.revoked:
        # Delegated credentials minted before this fresh web login stay invalid.
        account.access_reset_at = now
    identity.revoked = False
    account.role = role
    account.username = str(claims.get("preferred_username", ""))[:255]
    account.display_name = str(claims.get("name", "Microsoft-Konto"))[:255]
    account.last_login_at = now
    db.flush()
    return account
