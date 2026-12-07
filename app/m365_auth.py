# SPDX-License-Identifier: AGPL-3.0-only
"""Tenant-bound delegated Microsoft login and encrypted, persistent MSAL cache."""
import uuid
from dataclasses import dataclass, field

import msal
import requests
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from .models import IntegrationConfig, M365Connection, User

SCOPES = ["Files.Read", "Sites.Read.All"]


class M365Error(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@dataclass
class MicrosoftConfig:
    tenant_id: str
    client_id: str
    secret: str = field(repr=False)
    redirect_uri: str = ""


def cipher(settings):
    if not settings.token_key:
        raise M365Error("Der M365-Verschlüsselungsschlüssel fehlt. Bitte ./start.sh ausführen.", 503)
    try:
        return Fernet(settings.token_key.encode())
    except (ValueError, TypeError):
        raise M365Error("M365_TOKEN_KEY ist ungültig. Bitte einen gültigen Fernet-Schlüssel konfigurieren.", 503) from None


def decrypt(settings, value):
    try:
        return cipher(settings).decrypt(value.encode()).decode()
    except InvalidToken:
        raise M365Error("Die gespeicherte M365-Verbindung passt nicht zum Verschlüsselungsschlüssel. Bitte die Einrichtung prüfen.", 503) from None


def load_config(settings, sessions):
    with sessions() as db:
        record = db.get(IntegrationConfig, 1)
        if record:
            return MicrosoftConfig(record.tenant_id, record.client_id, decrypt(settings, record.secret_ciphertext),
                                   settings.base_url + "/m365/callback")
    if settings.m365_tenant_id and settings.m365_client_id and settings.m365_client_secret:
        cipher(settings)
        try:
            return MicrosoftConfig(str(uuid.UUID(settings.m365_tenant_id)), str(uuid.UUID(settings.m365_client_id)),
                                   settings.m365_client_secret, settings.base_url + "/m365/callback")
        except ValueError:
            raise M365Error("M365_TENANT_ID oder M365_CLIENT_ID ist keine gültige UUID. Bitte die Einrichtung prüfen.", 503) from None
    raise M365Error("Die Entra-Anmeldung ist noch nicht eingerichtet. Der Betreiber muss zuerst die App-Zugangsdaten lokal hinterlegen.", 503)


def make_msal(config, cache, offline_access=True):
    try:
        return msal.ConfidentialClientApplication(config.client_id,
            authority="https://login.microsoftonline.com/" + config.tenant_id,
            client_credential=config.secret, token_cache=cache, timeout=15,
            exclude_scopes=[] if offline_access else ['offline_access'])
    except (ValueError, requests.RequestException):
        raise M365Error("Die Microsoft-Anmeldung konnte nicht vorbereitet werden. Prüfe Mandanten-ID und Verbindung.", 503) from None


def access_token(settings, sessions, connection_id):
    config = load_config(settings, sessions)
    # Serializing refreshes prevents a stale web/worker cache from overwriting
    # a newly rotated refresh token from another process.
    with sessions.begin() as db:
        connection = db.scalar(select(M365Connection).where(M365Connection.id == connection_id).with_for_update())
        if not connection or not connection.cache_ciphertext:
            raise M365Error("Bitte verbinde dein Microsoft-Konto erneut.", 401)
        owner = db.get(User, connection.owner_id)
        if not owner or not owner.available or not owner.entra or owner.entra.tenant_id != connection.tenant_id or owner.entra.object_id != connection.object_id:
            raise M365Error("Diese Microsoft-Verbindung ist nicht für den Auftrag verfügbar.", 403)
        if connection.tenant_id != config.tenant_id or connection.client_id != config.client_id:
            raise M365Error("Die M365-Konfiguration wurde geändert. Bitte melde dich erneut an.", 401)
        cache = msal.SerializableTokenCache()
        cache.deserialize(decrypt(settings, connection.cache_ciphertext))
        client = make_msal(config, cache)
        account = next((a for a in client.get_accounts() if a.get("home_account_id") == connection.home_account_id
                        and a.get("local_account_id") == connection.object_id
                        and a.get("realm") == connection.tenant_id), None)
        if not account:
            raise M365Error("Bitte verbinde dieses Microsoft-Konto erneut.", 401)
        try:
            result = client.acquire_token_silent(SCOPES, account=account)
        except requests.RequestException:
            raise M365Error("Microsoft ist momentan nicht erreichbar. Bitte versuche es später erneut.", 503) from None
        if cache.has_state_changed:
            connection.cache_ciphertext = cipher(settings).encrypt(cache.serialize().encode()).decode()
        if not result or not result.get("access_token"):
            raise M365Error("Deine Microsoft-Anmeldung muss erneuert werden. Klicke auf «Mit Microsoft verbinden».", 401)
        return result["access_token"]
