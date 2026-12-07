# SPDX-License-Identifier: AGPL-3.0-only
"""Local operator bootstrap; never accepts or prints a client secret on the command line."""
import argparse
import os
import getpass
import uuid

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from .accounts import invalidate_entra_configuration
from .config import Settings
from .m365_auth import M365Error, cipher, load_config
from .models import IntegrationConfig, Job


def configure(settings, sessions, tenant, client, secret):
    tenant, client = str(uuid.UUID(tenant.strip())), str(uuid.UUID(client.strip()))
    secret = secret.strip()
    if not secret or len(secret) > 4096:
        raise ValueError('Bitte einen gültigen Clientschlüssel-Wert eingeben.')
    try:
        old = load_config(settings, sessions)
    except M365Error:
        old = None
    encrypted = cipher(settings).encrypt(secret.encode()).decode()
    with sessions.begin() as db:
        db.merge(IntegrationConfig(id=1, tenant_id=tenant, client_id=client, secret_ciphertext=encrypted))
        if not old or old.tenant_id != tenant or old.client_id != client:
            invalidate_entra_configuration(db)


def main():
    parser = argparse.ArgumentParser(description='Lokale Verwaltung von Audio-zu-Text')
    parser.add_argument('command', choices=['configure-entra', 'status', 'check-entra-upgrade', 'initialize-auth', 'reissue-local-admin'])
    args = parser.parse_args()
    settings = Settings.from_env()
    engine = create_engine(settings.database_url)
    sessions = sessionmaker(engine)
    try:
        if args.command in {"initialize-auth", "reissue-local-admin"}:
            from .local_credentials import bootstrap_admin
            bootstrap_admin(settings, sessions, os.environ.get("LOCAL_ADMIN_USERNAME", "admin"),
                            os.environ.get("LOCAL_ADMIN_INITIAL_PASSWORD_FILE", ""),
                            reissue=args.command == "reissue-local-admin")
            return
        if settings.auth_mode == "local" and args.command == "configure-entra":
            raise ValueError("Diese Installation verwendet lokale Konten.")
        if args.command == 'check-entra-upgrade':
            from migrations.identity_preflight_007 import inspect_006, require_unambiguous
            with engine.begin() as connection:
                connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                invalid, duplicates, conflicts, legacy = inspect_006(connection)
            print('Zu isolierende Microsoft-Dateiverbindungen:', ', '.join(map(str, conflicts)) or 'keine')
            print('Unzugeordnete Bestandsaufnahmen:', legacy)
            require_unambiguous(invalid, duplicates)
            print('Alle Entra-Kontozuordnungen sind eindeutig.')
            return
        if args.command == 'configure-entra':
            print('Single-Tenant-Entra-App einrichten. IDs wechseln beendet bestehende Sitzungen.')
            tenant = input('Verzeichnis-ID (Mandant): ')
            client = input('Anwendungs-ID (Client): ')
            secret = getpass.getpass('Geheimer Clientschlüssel (Wert, verdeckt): ')
            configure(settings, sessions, tenant, client, secret)
            print('Entra-Konfiguration verschlüsselt gespeichert.')
        else:
            try:
                load_config(settings, sessions)
                print('Entra-Konfiguration: vorhanden')
            except M365Error:
                print('Entra-Konfiguration: fehlt oder ist nicht lesbar')
            with sessions() as db:
                print('Bestandsaufnahmen ohne Besitzer:', db.scalar(select(func.count()).select_from(Job).where(Job.legacy_unassigned.is_(True))))
        print('Anmeldung:', settings.base_url + '/auth/login')
        print('Web-Umleitungs-URIs:', settings.base_url + '/auth/callback', settings.base_url + '/m365/callback')
    except (ValueError, M365Error) as exc:
        parser.exit(1, str(exc) + '\n')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
