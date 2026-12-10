<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Installation

## Voraussetzungen

- Docker Engine mit Compose v2 oder Docker Desktop; Zugriff auf den Docker-Daemon.
- Python 3, OpenSSL und curl für den Startassistenten. Auf macOS wird eine vorhandene Homebrew-Version von OpenSSL bevorzugt.
- Mindestens 8 GB Docker-RAM als Ausgangspunkt und mehrere GB freier Speicher für Images und Modelle.
- Für den optionalen Microsoft-Modus einen Entra-Mandanten mit Berechtigung zur App-Registrierung.
- Internet für den Download der Images und Modelle sowie für die optionale Microsoft-Anmeldung. Audio wird mit noScribe auf dem Server verarbeitet.

Die vorgebauten Images verwenden Linux und CPU-Verarbeitung. Beim ersten Start lädt der Worker die Modelle in ein dauerhaftes Docker-Volume.
Die zusammengehörigen CPU-Pakete stehen in `requirements-cpu.txt`. Der Worker
verwendet diese Datei auch als Versionsgrenzen für nachfolgende Installationen;
die abschliessende Prüfung lädt die nativen Bibliotheken tatsächlich. Ein
erfolgreicher Build ersetzt dennoch keine echte Probetranskription.

## Container-Basis

Ab `v0.1.0-beta.2` basieren die Anwendungscontainer auf `python:3.14.10-slim-trixie`
(Debian 13), die Datenbank auf `postgres:17-trixie`. Caddy bleibt Alpine-basiert.
Diese Containerbasis ist unabhängig vom Betriebssystem des Docker-Hosts.
Der veröffentlichte Tag `v0.1.0-beta.1` verwendet noch Bookworm. Bestehende
Installationen vor dem Wechsel gemäss [Trixie-Upgrade](upgrading-trixie.md) migrieren.

Stand 4. Dezember 2026 ist [Python 3.15.2](https://www.python.org/downloads/) die
neueste stabile Version. Die hier verwendeten nativen Audio-Pakete unterstützen
Python 3.14: Für Python 3.15 fehlen insbesondere passende offizielle
[Torchaudio-CPU-Pakete](https://download.pytorch.org/whl/cpu/torchaudio/) und
[ONNX-Runtime-Pakete](https://pypi.org/project/onnxruntime/#files).
Deshalb verwendet der gesamte Stack vorerst einheitlich Python 3.14.10.
Eine neuere Python-Version erst mit kompatiblen Paketen, vollständigem Worker-Build
und echter Probetranskription einschliesslich Sprechererkennung freigeben.

## Lokaler Einstieg

Für eine Neuinstallation dem [Homelab-Startassistenten](homelab.md) folgen. Für bestehende Installationen gelten weiterhin die Werte aus deren privater `.env`. Die lokalen Zertifikate befinden sich unter `tls/<APP_DOMAIN>.crt`. Der Assistent gibt die vollständige Adresse einschliesslich eines abweichenden Ports aus.

## Andere Domain oder Ports

`APP_DOMAIN`, `PORT` und `HTTP_PORT` in `.env` setzen, beispielsweise:

```dotenv
APP_DOMAIN=audio.example.com
PORT=443
HTTP_PORT=80
BIND_ADDRESS=127.0.0.1
```

Danach `./start.sh` erneut ausführen. Lokales DNS bzw. die Hosts-Datei, das
Zertifikatsvertrauen und die Entra-Umleitungsadressen müssen zur neuen Adresse passen.
Bei `PORT=8443` lauten die Browser-Adresse und Callbacks beispielsweise
`https://audio.example.com:8443`. `APP_DOMAIN` enthält nur den Hostnamen.

Für einen eigenen Server `BIND_ADDRESS` ausdrücklich auf dessen gewünschte
Netzwerkschnittstelle setzen. Die Datenbank und die internen Dienstports bleiben
innerhalb des Compose-Netzes. Nicht unbesehen Gunicorn oder MCP direkt veröffentlichen.

## Öffentliches HTTPS

Zwei unterstützte Betriebsarten:

- Ein vorgeschalteter Reverse Proxy stellt öffentliches HTTPS bereit und verbindet
  sich per HTTPS zum mitgelieferten Caddy. Er muss dessen Zertifikat prüfen und den
  kanonischen Hostnamen weitergeben. DNS, Zertifikat und `APP_DOMAIN` müssen zusammenpassen.
- Caddy ist direkt über die eigene Domain erreichbar. Dazu
  `CADDY_CONFIG=./caddy/Caddyfile.public` in `.env` setzen. Die öffentliche Konfiguration
  verwendet ACME TLS-ALPN; **TCP 443 muss direkt diesen Caddy erreichen**. Sie ist
  nicht für TLS-Terminierung durch einen vorgeschalteten Proxy geeignet. `PORT=443`
  verwenden. Zertifikate werden in `caddy-data` gespeichert und erneuert.

Das Compose-Manifest bindet auch im öffentlichen Modus lokale Zertifikatsdateien
schreibgeschützt ein. `start.sh` legt sie an; der öffentliche Caddy verwendet stattdessen
ACME. Die Portfreigabe, DNS-Einträge und Firewall bleiben Betreiberentscheidungen.

Bei Updates bestehender Installationen die eigene `APP_DOMAIN` ausdrücklich in `.env`
setzen. Die neutrale Voreinstellung gilt nur, wenn kein Wert konfiguriert wurde.
