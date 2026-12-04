<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Architektur

```mermaid
flowchart LR
    Browser[Webbrowser] --> Caddy[Caddy · HTTPS]
    API[REST-Client] --> Caddy
    AI[MCP-Client] --> Caddy
    Caddy --> Web[Flask / Gunicorn]
    Caddy --> MCP[MCP-Server]
    Web --> DB[(PostgreSQL)]
    MCP --> DB
    Worker[noScribe-Worker] <--> DB
    Importer[Dateiimport] <--> DB
    Notifier[Webhook-Zustellung] <--> DB
    Worker <--> Files[(Audiodateien)]
    Importer --> Files
    Web --> Entra[Microsoft Entra / Graph]
```

| Dienst | Verantwortung |
|---|---|
| `web` | Jinja-Weboberfläche, Sitzungen, REST-API, lokaler MCP-Upload |
| `mcp` | Werkzeuge, OAuth-/Tokenprüfung, benutzerbezogene Aufträge |
| `worker` | noScribe als separater Prozess, Status und Transkripte speichern |
| `importer` | Freigegebene Dateireferenzen herunterladen und validieren |
| `notifier` | Signierte Webhooks aus einer dauerhaften Outbox zustellen |
| `db` | Benutzer, Sitzungen, Aufträge, Transkripte und verschlüsselte Verbindungen |
| `caddy` | HTTPS, Routing und Uploadlimit; einziger veröffentlichter Dienst |
| `migrate`, `backfill` | Einmalige Schema- und bestehende Transkriptmigration beim Start |

Python/Flask, SQLAlchemy und Alembic bilden die Anwendung. Die Weboberfläche verwendet
Jinja, CSS und JavaScript ohne Frontend-Build. Die Modellinferenz übernimmt noScribe
mit faster-whisper/CTranslate2. Das Dockerfile fixiert den verwendeten noScribe-Commit.

## Aufträge und Dateien

Worker reservieren Aufträge mit PostgreSQL `FOR UPDATE SKIP LOCKED`. Heartbeats und
Leases verhindern, dass ein abgebrochener Auftrag unbegrenzt als laufend gilt.
Abgelaufene Aufträge werden als fehlgeschlagen markiert und können erneut gestartet
werden. Erfolgreiches Transkript, Auftragsstatus und Webhook-Outbox werden zusammen
in der Datenbank gespeichert. Webhooks können mehrfach eintreffen; Empfänger müssen
die Event-ID deduplizieren.

Originale liegen unter `data/recordings/<uuid>/`, getrennt von den Dateinamen der
Benutzer. Transkripte werden aus PostgreSQL gelesen; Arbeitskopien und Protokolle
liegen zusätzlich im Datenordner. Sprachmodelle liegen in einem eigenen Docker-Volume.

## Zugriffsgrenzen

Der Besitzer wird aus der Anmeldung abgeleitet. UI, REST und MCP prüfen Besitzer und
Freigabe; auch Anwendungsadministratoren können keine fremden Aufnahmen über diese
Schnittstellen lesen. Betreiber mit Zugriff auf Server, Datenbank oder Backups haben
technisch Zugriff auf die gespeicherten Inhalte. Es gibt keine Ende-zu-Ende-Verschlüsselung.

Browserformulare sind CSRF-geschützt; persönliche API-Tokens werden nur als Hash
gespeichert. Microsoft-Geheimnisse werden verschlüsselt gespeichert. Uploads werden
mit FFprobe geprüft. Externe Downloads und Webhooks prüfen TLS, Hosts, DNS-Ziele,
Grössenlimits und Weiterleitungen. Die Anwendung führt keine Shell-Befehle aus
Dateinamen oder Transkripttext aus.
