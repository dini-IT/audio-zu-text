<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.8.1

## Homelab-Start über HTTPS

Bei v0.8.0 konnte der erste Browseraufruf eine leere Antwort liefern, wenn Caddy noch startete. Der Startassistent zeigt die Browseradresse jetzt erst an, sobald die Anmeldeseite über den veröffentlichten HTTPS-Port lädt. Er prüft das Zertifikat für den konfigurierten Hostnamen und erwartet HTTP 200 mit dem HTML der Anmeldeseite. Dafür muss der DNS-Eintrag auf dem Docker-Rechner noch nicht eingerichtet sein.

Nach 90 Sekunden ohne erfolgreiche Antwort meldet der Assistent den letzten Fehler. Mit `docker compose logs --tail=50 caddy web` die Ursache prüfen und `./start.sh` erneut ausführen. Für die Prüfung wird `curl` auf dem Docker-Rechner benötigt.

Auf frischen Debian-13.8-VMs für AMD64 und ARM64 erschien das lokale Anmeldeformular im ersten Browseraufruf nach Ausgabe der Adresse. Die vorbereitete Microsoft-Einrichtungsseite, leere Antworten, Weiterleitungen und Zertifikatsfehler sind ebenfalls durch Regressionstests abgedeckt.

## Öffentliche Docker-Images

Unter **Assets** im [GitHub-Release](https://github.com/dini-IT/audio-zu-text/releases/tag/v0.8.1) das Quellarchiv und das Docker-Archiv für die eigene Architektur herunterladen. Die Docker-Archive enthalten jeweils Web, MCP und Worker und sind ohne GitHub-Anmeldung verfügbar. Die SHA-256-Prüfsummen stehen in `SHA256SUMS` und `SHA256SUMS-images`.

| Docker-Plattform | Archiv |
|---|---|
| Linux AMD64 (Intel oder AMD) | `audio-zu-text-v0.8.1-linux-amd64.tar` |
| Linux ARM64 (Apple Silicon oder ARM-Server) | `audio-zu-text-v0.8.1-linux-arm64.tar` |

Für eine **Neuinstallation** zuerst das passende Image-Archiv importieren, zum Beispiel auf AMD64 mit `docker load -i audio-zu-text-v0.8.1-linux-amd64.tar`. Auf ARM64 den ARM64-Dateinamen verwenden. Danach den Assistenten starten.

```sh
tar -xzf audio-zu-text-v0.8.1-source.tar.gz
cd audio-zu-text
./start.sh
```

Compose verwendet die importierten Images. PostgreSQL, Caddy und die Sprachmodelle benötigen bei einem ersten Start Internetzugang. [Homelab-Anleitung](homelab.md)

## Upgrade von v0.8.0

1. Laufende Aufträge abschliessen und die Installation sichern. [Backup und Wiederherstellung](operations.md)
2. Die neuen Images importieren und die Projektdateien auf v0.8.1 aktualisieren. Das bestehende Compose-Projekt, die private `.env`, Zertifikate, Schlüssel und Datenvolumes weiterverwenden.
3. Falls `IMAGE_TAG` in der `.env` festgelegt ist, auf `0.8.1` setzen. Eigene Image-Angaben in Compose-Overrides ebenfalls prüfen.
4. Im Installationsverzeichnis `./start.sh` ausführen und die ausgegebene Adresse im Browser öffnen.

v0.8.1 verwendet weiterhin das Datenbankschema `009` aus v0.8.0.
