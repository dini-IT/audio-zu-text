<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.9.0

## Hell, Dunkel oder System

Unter **Einstellungen → Darstellung** wählst du das Farbschema für dein Konto. Die Vorschau wechselt sofort und die Auswahl wird automatisch gespeichert. Das funktioniert mit lokalen Konten und mit Microsoft Entra.

**System** ist der Standard für neue und bestehende Konten. Wechselt dein Gerät abends in den Dunkelmodus, folgt die geöffnete Seite automatisch. Mit **Hell** oder **Dunkel** bleibt die Darstellung auf allen Geräten gleich. Vor der Anmeldung gilt die Systemeinstellung.

Die Darstellung umfasst auch die Transkriptsuche, den Audioplayer und die API-Dokumentation. Für bessere Lesbarkeit passt die Oberfläche die Helligkeit eigener Markenfarben an.

## Sicherere Sprechererkennung

Der Worker prüft vor dem Laden die SHA-256-Prüfsummen der mitgelieferten Sprechermodelle und ihrer Konfiguration. Er lädt die Modelle mit eingeschränkten Datentypen. Bei abweichenden Dateien bricht er die Sprechererkennung ab.

PyTorch, TorchAudio, beide Lightning-Pakete und setuptools wurden aktualisiert. Die fünf bisherigen Ausnahmen im Python-Paketabgleich entfallen. Die CI testet auf AMD64 und ARM64 eine deutsche Aufnahme mit einer Stimme und einen englischen Dialog mit zwei Stimmen. [Details zur Sicherheitsprüfung](security-review.md)

## Öffentliche Docker-Images

Lade unter [Assets für v0.9.0](https://github.com/dini-IT/audio-zu-text/releases/tag/v0.9.0) das Quellarchiv und **ein** Docker-Archiv herunter. Jedes Docker-Archiv enthält Web, MCP und Worker. Für die Downloads ist keine Anmeldung nötig.

| Docker-Plattform | Archiv |
|---|---|
| Linux AMD64 (Intel oder AMD) | [audio-zu-text-v0.9.0-linux-amd64.tar](https://github.com/dini-IT/audio-zu-text/releases/download/v0.9.0/audio-zu-text-v0.9.0-linux-amd64.tar) |
| Linux ARM64 (Apple Silicon oder ARM-Server) | [audio-zu-text-v0.9.0-linux-arm64.tar](https://github.com/dini-IT/audio-zu-text/releases/download/v0.9.0/audio-zu-text-v0.9.0-linux-arm64.tar) |

Die SHA-256-Prüfsummen stehen in `SHA256SUMS` für Quellarchiv und Prüfberichte sowie in `SHA256SUMS-images` für die Docker-Archive.

## Neuinstallation

Auf AMD64 im Downloadverzeichnis ausführen. Auf ARM64 in der ersten Zeile `amd64` durch `arm64` ersetzen.

```sh
docker load -i audio-zu-text-v0.9.0-linux-amd64.tar
tar -xzf audio-zu-text-v0.9.0-source.tar.gz
cd audio-zu-text
./start.sh
```

Der Assistent zeigt die HTTPS-Adresse an, sobald die Anmeldeseite erreichbar ist. Für PostgreSQL, Caddy und die Sprachmodelle ist beim ersten Start Internetzugang erforderlich. [Homelab-Anleitung](homelab.md)

## Upgrade von v0.8.x

1. Laufende Aufträge abschliessen und die Installation einschliesslich Datenbank sichern. [Backup und Wiederherstellung](operations.md)
2. Das passende Docker-Archiv mit `docker load` importieren und die Projektdateien auf v0.9.0 aktualisieren. Bestehendes Compose-Projekt, private `.env`, Schlüssel, Zertifikate und Datenvolumes beibehalten.
3. Falls `IMAGE_TAG` in der `.env` gesetzt ist, den Wert auf `0.9.0` ändern. Eigene Image-Angaben in Compose-Overrides ebenfalls prüfen.
4. Im Installationsverzeichnis `./start.sh` oder bei einer bestehenden Compose-Installation `docker compose up -d` ausführen. Anschliessend mit `docker compose ps` die Dienste prüfen.

Der Migrationsdienst aktualisiert das Datenbankschema automatisch von `009` auf `010`. Er ergänzt `users.theme` mit dem Standardwert `system`. Die Migration ändert weder Aufnahmen noch Transkripte. Es sind keine neuen Umgebungsvariablen erforderlich.
