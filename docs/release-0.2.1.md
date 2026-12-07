<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.2.1

Der Link «Aus Microsoft 365» entfällt in der Hauptnavigation und neben der Überschrift «Neue Transkription». Unter «Meine Aufnahmen» lassen sich Audiodateien hochladen, im Reiter «YouTube» Videos und Livestreams per Link einreichen. Die Microsoft-Anmeldung und die Verwaltung bestehender Verbindungen sind weiterhin verfügbar.

## Installation und Upgrade von 0.2.0

Für eine neue Installation dem [Getting Started](getting-started.md) folgen. Für ein Upgrade laufende Aufträge abschliessen lassen und [Datenbank, Aufnahmen und Konfiguration sichern](operations.md#konsistentes-backup). Im bestehenden Checkout den Release-Tag auswählen und die Dienste aktualisieren.

```sh
git fetch --tags origin
git switch --detach v0.2.1
./start.sh
docker compose ps
```

Die Version verwendet das bestehende Datenbankschema `006`. Nach dem Start «Meine Aufnahmen» und «YouTube» öffnen. Auf beiden Seiten soll die Hauptnavigation ohne den Microsoft-365-Importlink erscheinen. Unter «Neue Transkription» soll das Uploadformular sichtbar sein.
