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
| `importer` | Freigegebene Dateireferenzen herunterladen, validieren und abgelaufene Aufnahmen bereinigen |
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

### Abbruch und Aufbewahrung

Ein Besitzer kann eigene wartende Aufträge direkt auf `cancelled` setzen. Bei
`running` oder `importing` wird unter einer Zeilensperre `cancelling` gesetzt;
die Lease bleibt bis zur Bestätigung bestehen. Der Heartbeat stoppt die Verarbeitung.
Der noScribe-Prozess samt Unterprozessen erhält SIGTERM, nach spätestens fünf
Sekunden SIGKILL. Erst nach dem Beenden bestätigt der Worker `cancelled` und legt
das Webhook-Ereignis an. Die abschliessende Zeilensperre verhindert, dass ein parallel
fertig werdender Prozess nach einem Abbruch noch ein Transkript veröffentlicht.
Ein überfälliger, unbestätigter Abbruch wird als Fehler markiert, nicht als Erfolg.

Persönliche Fristen stehen in `users.retention_days`, die zentrale Höchstfrist in
`retention_settings`. `NULL` bedeutet ausgeschaltet; die kürzere gesetzte Frist gilt.
Die Bereinigung im Importer wählt nur beendete Aufträge ohne Lease aus. Sie sperrt
jeden Auftrag einzeln, prüft Fristen erneut unter Lesesperren auf den Regeln und
entfernt zuerst das UUID-Dateiverzeichnis, dann Transkript, Webhook-Outbox und Auftrag
in einer Transaktion. Gesperrte Aufträge werden übersprungen. Bei Dateifehlern oder
einem Absturz bleiben Datenbankeinträge zur erneuten Bereinigung erhalten. Nach einem
Neustart eines Auftrags gilt die Frist erst ab dessen erneutem Ende.

### Warteschlange und Wartezeit

Die Position zählt alle verarbeitungsbereiten wartenden Aufträge, unabhängig vom
Besitzer, ab 1. Laufende Aufträge zählen nicht zur Position, aber zur Wartezeit.
Worker und Anzeige verwenden dieselbe Reihenfolge: Erstellzeit, bei Gleichstand
Auftrags-ID. Noch nicht abgeschlossene MCP-Dateidownloads erhalten erst nach dem
Import eine Position; sie können sich dann gemäss ihrer ursprünglichen Erstellzeit
einreihen. Die Anzeige ist eine Momentaufnahme, keine reservierte Position.

Die Wartezeit beschreibt den **Start**, nicht das Ende der eigenen Transkription.
Sie verwendet höchstens 30 erfolgreiche Aufträge der letzten 30 Tage je Modell
und mit beziehungsweise ohne Sprechererkennung. Mindestens drei Aufnahmen ab
30 Sekunden sind nötig; Downloadzeit wird aus der gemessenen Laufzeit entfernt.
Aus Laufzeit pro Audiosekunde entsteht ein bewusst breiter Bereich: mindestens
70–150 Prozent des Medians, bei stärkerer Streuung bis zu den Quartilen erweitert.
Das ist eine grobe Orientierung, kein statistisches Konfidenzintervall.

Für laufende Aufträge wird bereits verstrichene Rechenzeit abgezogen. Verfügbare
Worker werden berücksichtigt. Fehlen Vergleichsdaten oder Audiodauern, dauern
laufende Aufträge länger als der geschätzte Bereich oder fehlen frische Heartbeats,
bleibt die Zeit offen. Ein freier, bereiter Worker kann dagegen ohne Erfahrungswerte
einen unmittelbaren Start anzeigen. Hardwareänderungen und wechselnde Serverlast
können die Schätzung verschieben. Die Live-Prozentanzeige wird nicht linear in
Restzeit umgerechnet, weil ihre Phasen unterschiedlich viel Rechenzeit benötigen.

Nur Position und zusammengefasste Schätzwerte verlassen den Server. Dateinamen,
Benutzer, IDs und Inhalte fremder Aufträge bleiben verborgen. Die Berechnung wird
für alle sichtbaren Aufträge einer Listenseite gemeinsam durchgeführt.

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
