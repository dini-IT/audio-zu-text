<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Installation

## Voraussetzungen

- Docker Engine mit Compose v2 oder Docker Desktop; Zugriff auf den Docker-Daemon.
- Python 3 und OpenSSL; auf macOS wird eine vorhandene Homebrew-Version von OpenSSL bevorzugt.
- Mindestens 8 GB Docker-RAM als Ausgangspunkt und mehrere GB freier Speicher für Images und Modelle.
- Microsoft-Entra-Mandant und Berechtigung zur Registrierung einer Anwendung.
- Internet für Build, Modell-Download und Microsoft-Anmeldung. Audio wird mit noScribe auf dem Server verarbeitet.

Die mitgelieferten Images verwenden Linux und CPU-Verarbeitung. Native Abhängigkeiten
sind umfangreich; der erste Build und Modell-Download dauern entsprechend länger.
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

1. Repository klonen und starten:

   ```sh
   git clone --branch v0.1.0-beta.2 https://github.com/dini-IT/audio-zu-text.git
   cd audio-zu-text
   ./start.sh
   ```

   Bei fehlender `.env` erzeugt `start.sh` zufällige Datenbank- und Sitzungsschlüssel.
   Ein fehlender `M365_TOKEN_KEY` wird ergänzt; bestehende Geheimnisse werden erhalten.
   `.env.example` beschreibt die Optionen, enthält aber keine nutzbaren Geheimnisse.
   Die Platzhalter daraus nicht als Zugangsdaten übernehmen.

2. `audio.test` lokal auf `127.0.0.1` auflösen, z. B. mit diesem Eintrag in `/etc/hosts`:

   ```text
   127.0.0.1 audio.test
   ```

3. Dem **konkret erzeugten** Zertifikat `tls/audio.test.crt` im lokalen
   Betriebssystem/Browser vertrauen. Für den macOS-Anmeldeschlüsselbund:

   ```sh
   security add-trusted-cert -r trustRoot -p ssl      -k "$HOME/Library/Keychains/login.keychain-db" tls/audio.test.crt
   ```

   Auf anderen Systemen den Zertifikatsspeicher nach den Vorgaben des Betriebssystems
   verwenden. Keine Zertifikatsprüfung abschalten. Selbstsignierte Zertifikate sind
   für den lokalen Einstieg gedacht, nicht für öffentlich erreichbare Installationen.

4. [Entra konfigurieren](entra.md), dann `https://audio.test` öffnen.
   Der Setup-Befehl benötigt einen gestarteten Webdienst:

   ```sh
   docker compose exec web python -m app.manage configure-entra
   ```

5. Dienstzustand und Modellvorbereitung prüfen:

   ```sh
   docker compose ps
   docker compose logs --tail=100 worker
   ```

`BIND_ADDRESS=127.0.0.1` gibt standardmässig nur Ports auf dem eigenen Rechner frei.
Die Domain `.test` ist für Tests reserviert und muss lokal aufgelöst werden.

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
