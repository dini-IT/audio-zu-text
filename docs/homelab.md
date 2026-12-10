<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text im Homelab

Quellarchiv und Docker-Archiv für die eigene Architektur aus dem [GitHub-Release](https://github.com/dini-IT/audio-zu-text/releases/tag/v0.8.1) herunterladen. Das Docker-Archiv mit `docker load -i audio-zu-text-v0.8.1-linux-amd64.tar` bzw. `docker load -i audio-zu-text-v0.8.1-linux-arm64.tar` importieren und das Quellarchiv auf dem Docker-Rechner entpacken. Du brauchst Docker mit Compose v2, Python 3, OpenSSL, curl, mindestens 8 GB RAM für Docker, mehrere GB freien Speicher und beim ersten Start Internetzugang. Der Worker transkribiert auf der CPU.

Im entpackten Verzeichnis ausführen:

```sh
./start.sh
```

Der Assistent fragt bei einer Neuinstallation nach dem Installationsort und der Anmeldung. Mit Eingabe übernimmst du den Vorschlag. Er prüft, ob die Ports auf der gewählten Schnittstelle frei sind. Für einen belegten Port kannst du im Dialog einen anderen wählen.

| Installationsort | Voreinstellung | Zugriff |
|---|---|---|
| `rechner` | `https://localhost:8443`, HTTP 8080 | Auf dem Docker-Rechner, ohne DNS-Eintrag |
| `server` | Eigener DNS-Name, HTTPS 443 und HTTP 80 | Von Geräten im Heimnetz, über die angegebene LAN-IP |

Für den Server z. B. im eigenen DNS einen A-Eintrag von `audio.home.arpa` auf die tatsächliche LAN-IP anlegen. Für Zugriff nur im Heimnetz genügt internes DNS. Bei einem vorhandenen Reverse Proxy den öffentlichen Host weiterreichen und dessen Backend-Verbindung per HTTPS prüfen. [Netzwerk und Zertifikate](installation.md#öffentliches-https)

**Anmeldung.** Voreingestellt sind lokale Konten. Der Assistent zeigt die Browseradresse, sobald er die Anmeldeseite über den veröffentlichten HTTPS-Port mit gültigem Zertifikat abrufen kann. Dazu muss der DNS-Eintrag auf dem Docker-Rechner noch nicht eingerichtet sein. Für den ersten lokalen Login nennt er den Pfad zum Initialpasswort und die Zertifikatsdatei. Bei internem TLS den ausgegebenen SHA-256-Fingerabdruck prüfen und dem Zertifikat auf dem Browsergerät vertrauen. Als lokaler Admin ein neues Passwort setzen, Authenticator einrichten und die Wiederherstellungscodes sichern. Für Microsoft 365 im Assistenten `m365` wählen und den ausgegebenen Callback in Entra registrieren. [Microsoft-Anmeldung](entra.md)

**Funktionstest.** Nach dem ersten Login unter **Erste Schritte → Beispiel öffnen** die 14-sekündige Beispieldatei herunterladen. **Audiodatei auswählen**, die M4A-Datei wählen und **Transkribieren** anklicken. Nach dem ersten Modell-Download arbeitet der Worker die Warteschlange ab. Wenn der Auftrag **Fertig** meldet, im Ergebnis nach **Vertrauen** suchen und den Treffer anhören. Die integrierte Hörprobe allein prüft den Worker noch nicht.

Falls die Anmeldeseite nach 90 Sekunden noch nicht antwortet, zeigt der Assistent den letzten Fehler an. Mit `docker compose logs --tail=50 caddy web` die Ursache prüfen und `./start.sh` erneut ausführen.

**Später erneut starten.** Im selben Verzeichnis `./start.sh` ausführen. Domain, Ports, Konten und Schlüssel werden wiederverwendet. Datenbank, Modelle, hochgeladene Dateien und die private `.env` aufbewahren. [Backup und Wiederherstellung](operations.md)

### Automatisierter Start

Für einen frischen LAN-Server, mit eigener IP und DNS-Namen:

```sh
./start.sh --target server --bind 192.168.1.20 --domain audio.home.arpa --auth local
```

Für eine zusätzliche, getrennte lokale Testinstallation einen eigenen Ordner und Compose-Projektnamen verwenden:

```sh
COMPOSE_PROJECT_NAME=audio-demo ./start.sh --target rechner --port 9443 --http-port 9080
```

Compose verwendet versionierte, vorgebaute Images für Webdienst, MCP und Worker. Die übrigen App-Dienste verwenden das Web-Image. Die Release-Pipeline erstellt Images für Linux AMD64 und ARM64. Wer Branch-Images in einer eigenen Registry vorbereitet, setzt beim ersten Start `IMAGE_PREFIX` (z. B. `registry.example.org/audio-zu-text`) und `IMAGE_TAG`. Beide Werte werden für Neustarts gespeichert. Für die Entwicklung aus dem Quellcode gibt es `./start.sh --source-build`.
