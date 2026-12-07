# SPDX-License-Identifier: AGPL-3.0-only
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import URL
from .transcription_models import DEFAULT_MODEL
from .branding import Branding


def validate_domain(value):
    if not isinstance(value, str) or len(value) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in value.split(".")
    ):
        raise ValueError("APP_DOMAIN muss ein gültiger DNS-Name in Kleinbuchstaben sein, ohne Protokoll, Port oder Pfad.")
    return value


def normalize_origin(value):
    parts = urlsplit(value)
    if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password
            or parts.path not in {"", "/"} or parts.query or parts.fragment):
        raise ValueError("Die Basisadresse muss eine vollständige HTTP(S)-Origin ohne Pfad oder Zugangsdaten sein.")
    domain = validate_domain(parts.hostname)
    port = parts.port
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("PORT muss zwischen 1 und 65535 liegen.")
    standard = 443 if parts.scheme == "https" else 80
    return f"{parts.scheme}://{domain}" + (f":{port}" if port and port != standard else "")


@dataclass(frozen=True)
class Settings:
    database_url: URL | str
    data_dir: Path
    secret_key: str = field(repr=False)
    max_upload_mb: int = 500
    model: str = DEFAULT_MODEL
    job_timeout: int = 21600
    lease_seconds: int = 180
    token_key: str = field(default="", repr=False)
    base_url: str = "https://audio.test"
    trust_proxy: bool = False
    auth_mode: str = "m365"
    m365_tenant_id: str = ""
    m365_client_id: str = ""
    m365_client_secret: str = field(default="", repr=False)
    webhook_allowed_hosts: tuple[str, ...] = ()
    webhook_ca_bundle: str = ""
    mcp_file_hosts: tuple[str, ...] = ("files.oaiusercontent.com",)
    mcp_file_private_hosts: tuple[str, ...] = ()
    mcp_file_ca_bundle: str = ""
    branding: Branding = field(default_factory=Branding)

    def __post_init__(self):
        if self.auth_mode not in {"m365", "local"}:
            raise ValueError("AUTH_MODE muss m365 oder local sein.")
        object.__setattr__(self, "base_url", normalize_origin(self.base_url))

    @property
    def domain(self):
        return urlsplit(self.base_url).hostname

    @classmethod
    def from_env(cls):
        secret = os.environ.get("SECRET_KEY")
        if not secret:
            raise RuntimeError("SECRET_KEY fehlt. Bitte ./start.sh ausführen.")
        model = os.environ.get("NOSCRIBE_MODEL", DEFAULT_MODEL)
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", model):
            raise ValueError("NOSCRIBE_MODEL darf nur Buchstaben, Zahlen, _ und - enthalten.")
        domain = validate_domain(os.environ.get("APP_DOMAIN", "audio.test"))
        port = int(os.environ.get("PORT", "443"))
        return cls(
            database_url=URL.create(
                "postgresql+psycopg", username=os.environ.get("POSTGRES_USER", "noscribe"),
                password=os.environ["POSTGRES_PASSWORD"],
                host=os.environ.get("POSTGRES_HOST", "db"),
                port=int(os.environ.get("POSTGRES_PORT", "5432")),
                database=os.environ.get("POSTGRES_DB", "noscribe"),
            ),
            auth_mode=os.environ.get("AUTH_MODE", "m365"),
            data_dir=Path(os.environ.get("DATA_DIR", "/data")).resolve(),
            secret_key=secret,
            max_upload_mb=int(os.environ.get("MAX_UPLOAD_MB", "500")),
            model=model,
            job_timeout=int(os.environ.get("JOB_TIMEOUT_SECONDS", "21600")),
            token_key=os.environ.get("M365_TOKEN_KEY", ""),
            base_url=f"https://{domain}:{port}",
            trust_proxy=os.environ.get("TRUST_PROXY", "false").lower() == "true",
            m365_tenant_id=os.environ.get("M365_TENANT_ID", ""),
            m365_client_id=os.environ.get("M365_CLIENT_ID", ""),
            m365_client_secret=os.environ.get("M365_CLIENT_SECRET", ""),
            webhook_allowed_hosts=tuple(host.strip().lower() for host in os.environ.get("WEBHOOK_ALLOWED_HOSTS", "").split(",") if host.strip()),
            webhook_ca_bundle=os.environ.get("WEBHOOK_CA_BUNDLE", ""),
            mcp_file_hosts=tuple(h.strip().lower() for h in os.environ.get("MCP_FILE_HOSTS", "files.oaiusercontent.com").split(",") if h.strip()),
            mcp_file_private_hosts=tuple(h.strip().lower() for h in os.environ.get("MCP_FILE_PRIVATE_HOSTS", "").split(",") if h.strip()),
            mcp_file_ca_bundle=os.environ.get("MCP_FILE_CA_BUNDLE", ""),
            branding=Branding.from_env(),
        )
