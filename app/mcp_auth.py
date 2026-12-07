# SPDX-License-Identifier: AGPL-3.0-only
"""Validate delegated Entra access tokens or existing owner-bound personal tokens."""
import logging
import threading
import uuid

import anyio
import jwt
from mcp.server.auth.provider import AccessToken

from .accounts import tenant_accounts
from .api_tokens import resolve_bearer_user
from .m365_auth import M365Error, load_config
from .models import EntraIdentity, User

READ = "Transcriptions.Read"
WRITE = "Transcriptions.Write"
logger = logging.getLogger(__name__)


def reject(reason):
    # Only fixed reason codes are logged: never tokens, claims, or identifiers.
    logger.warning("MCP authentication rejected: %s", reason)
    return None


class TokenVerifier:
    def __init__(self, settings, sessions):
        self.settings, self.sessions = settings, sessions
        self.resource = settings.base_url + "/mcp"
        self._tenant, self._keys = None, None
        self._lock = threading.Lock()

    def scope(self, name):
        return self.resource + "/" + name

    def metadata(self):
        config = load_config(self.settings, self.sessions)
        return dict(resource=self.resource,
            authorization_servers=["https://login.microsoftonline.com/" + config.tenant_id + "/v2.0"],
            scopes_supported=[self.scope(READ), self.scope(WRITE)], bearer_methods_supported=["header"],
            resource_documentation=self.settings.base_url + "/settings/mcp")

    def verify(self, raw):
        if self.settings.auth_mode == "local":
            return None
        if not raw:
            return reject("missing_token")
        if len(raw) > 16384:
            return reject("token_too_long")
        try:
            if raw.startswith("dit_"):
                user = resolve_bearer_user(self.settings, self.sessions, "Bearer " + raw)
                if not user:
                    return reject("personal_token_invalid_or_user_inactive")
                return AccessToken(token=raw, client_id="personal-token", subject=str(user.id),
                    scopes=[self.scope(READ), self.scope(WRITE)], resource=self.resource)
            config = load_config(self.settings, self.sessions)
            issuer = "https://login.microsoftonline.com/" + config.tenant_id + "/v2.0"
            with self._lock:
                if self._tenant != config.tenant_id:
                    self._keys = jwt.PyJWKClient("https://login.microsoftonline.com/" + config.tenant_id + "/discovery/v2.0/keys",
                                               lifespan=300, timeout=10)
                    self._tenant = config.tenant_id
                keys = self._keys
            key = keys.get_signing_key_from_jwt(raw).key
            claims = jwt.decode(raw, key, algorithms=["RS256"], audience=config.client_id, issuer=issuer,
                options={"require": ["exp", "nbf", "iat", "aud", "iss", "tid", "oid", "sub", "scp", "ver", "azp"]})
            if claims["tid"] != config.tenant_id or claims["ver"] != "2.0":
                return reject("wrong_tenant_or_token_version")
            if not isinstance(claims.get("roles"), list) or not {"Audio.User", "Audio.Admin"}.intersection(claims["roles"]):
                return reject("missing_app_role")
            if not isinstance(claims["scp"], str):
                return reject("invalid_scope_claim")
            delegated = set(claims["scp"].split())
            if READ not in delegated:
                return reject("missing_read_scope")
            identity = str(uuid.UUID(claims["oid"]))
            client_id = str(uuid.UUID(claims["azp"]))
            with self.sessions() as db:
                user = db.scalar(tenant_accounts(config.tenant_id).where(
                    EntraIdentity.object_id == identity, User.available))
            if not user:
                return reject("user_not_registered_or_inactive")
            if user.access_reset_at and claims["iat"] <= user.access_reset_at.timestamp():
                return reject("token_precedes_withdrawal")
            return AccessToken(token=raw, client_id=client_id, subject=str(user.id),
                scopes=[self.scope(scope) for scope in (READ, WRITE) if scope in delegated],
                expires_at=int(claims["exp"]), resource=self.resource)
        except jwt.ExpiredSignatureError:
            return reject("token_expired")
        except jwt.InvalidAudienceError:
            return reject("wrong_audience")
        except jwt.InvalidIssuerError:
            return reject("wrong_issuer")
        except jwt.MissingRequiredClaimError:
            return reject("missing_required_claim")
        except jwt.PyJWKClientError:
            return reject("signing_key_unavailable")
        except jwt.PyJWTError:
            return reject("invalid_signature_or_claims")
        except M365Error:
            return reject("entra_configuration_unavailable")
        except (ValueError, TypeError, KeyError):
            return reject("invalid_identity_claims")

    async def verify_token(self, token):
        return await anyio.to_thread.run_sync(self.verify, token)
