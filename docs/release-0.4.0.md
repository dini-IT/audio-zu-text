<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.4.0

## YouTube per REST und MCP transkribieren

Automatisierungen können einen YouTube-Link per `POST /api/v1/jobs/youtube` mit einem persönlichen Bearer-Token und einem JSON-Objekt mit dem Feld `url` einreichen. Die Antwort enthält die Auftrags-ID und verweist im Header `Location` auf den Status. Sobald dieser `completed` erreicht, ist das Transkript als TXT oder HTML verfügbar. [REST-Beispiel](api.md#youtube-video-oder-livestream-einreichen)

Videos, archivierte Übertragungen und laufende Livestreams verwenden dieselben Optionen wie in der Weboberfläche. Bei laufenden Streams transkribiert `after_stream` nach dem Ende der Aufnahme. Mit `live_preview` erscheint während der Aufzeichnung vorläufiger Text in der Webansicht. Die Aufnahme beginnt, sobald ein Worker frei ist.

Das vorhandene MCP-Werkzeug `transcribe_youtube` arbeitet mit denselben Aufträgen. Verwende pro Auftrag einen eigenen Schlüssel. Bei einem erneuten Start desselben Videos mit demselben Konto und denselben Optionen liefert der REST-Header `Idempotency-Key` beziehungsweise das MCP-Argument `idempotency_key` die bereits vorhandene Auftrags-ID. [MCP-Beispiel](mcp.md#youtube-link-transkribieren)

## Installation und Upgrade von 0.3.0

Für die Neuinstallation dem [Getting Started](getting-started.md) folgen. Beim Upgrade laufende Aufträge abschliessen lassen und [Datenbank, Aufnahmen und Konfiguration sichern](operations.md#konsistentes-backup). Anschliessend im bestehenden Checkout ausführen.

```sh
git fetch --tags origin
git switch --detach v0.4.0
./start.sh
docker compose ps
```

Die Installation verwendet weiterhin Datenbankschema `006`, die bestehenden Benutzerberechtigungen und den vorhandenen noScribe-Worker. Zur Funktionsprüfung einen öffentlich abspielbaren YouTube-Link einreichen und das fertige Transkript über die REST-API und `get_transcript` abrufen.
