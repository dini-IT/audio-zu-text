<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text

Selbst gehostete Transkription mit **noScribe**, Webanmeldung über Microsoft Entra oder lokale Konten,
Weboberfläche, REST-API und MCP. Audiodateien werden auf dem eigenen Server verarbeitet.

Der Einstieg für v0.8.1 umfasst lokale Konten, einen Homelab-Startassistenten und ein mitgeliefertes Hörbeispiel. [Auf dem eigenen Rechner oder im Heimnetz starten](docs/homelab.md)

## Funktionen

- Audio hochladen, Verarbeitung verfolgen, Original und Transkript herunterladen.
- Live-Transkript und geschätzter Fortschritt in Prozent während der Verarbeitung.
- Fertige Transkripte in Absätzen lesen, nach Begriffen suchen und über eine Zeitmarke oder «Treffer anhören» zur Audiostelle springen. Eingabe und Umschalt+Eingabe wechseln zwischen Treffern.
- Warteschlangenposition und grobe Wartezeit bis zum Start.
- Wartende oder laufende Transkriptionen abbrechen und später neu starten.
- Optionale persönliche Aufbewahrungsfrist und zentrale Höchstfrist für Aufnahmen.
- Neutraler Auftritt; eigener Name, Untertitel, Logo und Farben konfigurierbar.
- TXT- und HTML-Export, Sprachauswahl und optionale Sprechererkennung.
- Persönliche Benutzerbereiche mit den Rollen `Audio.User` und `Audio.Admin`.
- Unter **Administration** sehen Administratoren die Konten der Installation, ihre Rolle, ihren Zugangsstatus und die letzte Webanmeldung. Die Übersicht lässt sich nach Name oder Benutzername durchsuchen. Im M365-Modus erscheinen Konten nach ihrer ersten erfolgreichen Anmeldung im konfigurierten Mandanten.
- Import aus OneDrive und SharePoint. YouTube-Videos und Livestreams lassen sich über die Weboberfläche, die [REST-API](docs/api.md#youtube-video-oder-livestream-einreichen) und [MCP](docs/mcp.md#youtube-link-transkribieren) transkribieren. Bei laufenden Streams ist eine Live-Vorschau wählbar.
- REST-API mit persönlichen Tokens und signierten Webhooks.
- MCP-Werkzeuge für authentifizierte KI-Clients, inklusive lokaler Dateiübertragung.

| Modell | Verwendung |
|---|---|
| `large-v3-turbo` | Standard; höhere Transkriptionsqualität |
| `small` | Schnellere Verarbeitung, besonders auf CPUs |

Die Modellwahl pro Auftrag ist über MCP verfügbar. Die Weboberfläche verwendet das
konfigurierte Standardmodell. Die Modelle werden beim ersten Start heruntergeladen.
Der eigene Anwendungscode ergänzt noScribe um Benutzerverwaltung, Auftragsverarbeitung
und Schnittstellen; er enthält kein eigenes trainiertes Sprachmodell.

## Getting Started

Für den Einstieg brauchst du einen Docker-Rechner (Linux-Container, Compose v2+),
Python 3, OpenSSL, curl, mindestens 8 GB Docker-RAM, mehrere GB freien Speicher. Für den M365-Modus brauchst du zusätzlich
einen Microsoft-Entra-Mandanten mit Berechtigung zur App-Registrierung. Die geprüfte
Referenzinstallation verwendet Debian 13, 4 CPUs und 16 GiB RAM; der Worker rechnet auf der CPU.

Ab `v0.1.0-beta.2` verwendet die Anwendung **Debian 13 (Trixie)** für
die Python-3.14.10-Container und PostgreSQL 17. Caddy verwendet Alpine Linux.
Die [Versionswahl](docs/installation.md#container-basis) berücksichtigt die
verfügbaren nativen Audio-Pakete.
Beta 1 verwendet noch Bookworm; vor dem Wechsel bestehender Installationen
die [Trixie-Upgrade-Anleitung](docs/upgrading-trixie.md) beachten.

### Neuinstallation mit lokalen Konten

Das zur gewünschten Version gehörende Tar-Archiv von der [Release-Seite](https://github.com/dini-IT/audio-zu-text/releases) herunterladen und entpacken. Im entpackten Verzeichnis `./start.sh` ausführen und **local** für lokale Konten bestätigen.

- **Auf meinem Rechner** – `rechner` wählen und die ausgegebene Adresse öffnen. Der Vorschlag ist `https://localhost:8443`.
- **Auf meinem Server** – `server` wählen, den internen DNS-Namen und die LAN-IP angeben. Die Ausgabe zeigt, welchen DNS-Eintrag die anderen Geräte im Heimnetz brauchen.

Die [Homelab-Anleitung](docs/homelab.md) führt vom ersten Login bis zum eigenen Transkript der Beispieldatei.

### Neuinstallation mit Microsoft Entra

1. Release auspacken und für Entra starten.

   ```sh
   ./start.sh --target rechner --auth m365
   ```

   Das Skript erzeugt `.env` mit zufälligen Geheimnissen sowie ein lokales Zertifikat.
   Beim ersten Start werden Container-Images und Sprachmodelle heruntergeladen. `.env.example` enthält nur
   Platzhalter; nicht als fertige Zugangskonfiguration kopieren.

2. Für den lokalen Einstieg die ausgegebene Adresse öffnen und dem erzeugten
   Zertifikat `tls/localhost.crt` gezielt vertrauen. Die App ist zunächst nur auf
   dem Docker-Rechner erreichbar. Für einen Server Domain, DNS und HTTPS gemäss
   [Installation](docs/installation.md) einrichten.
3. Eine eigene Entra-App mit Web-Callback `https://localhost:8443/auth/callback`
   registrieren. Rollen `Audio.User` und `Audio.Admin` anlegen, Benutzerzuweisung
   verlangen und das eigene Betreiberkonto `Audio.Admin` zuweisen. Die konkreten
   Schritte stehen unter [Entra](docs/entra.md).
4. Entra auf dem Docker-Rechner eintragen; den Clientschlüssel verdeckt eingeben:

   ```sh
   docker compose exec web python -m app.manage configure-entra
   docker compose ps
   docker compose logs --tail=100 worker
   ```

5. Die konfigurierte Browseradresse öffnen, mit Microsoft anmelden und eine kurze eigene
   Audioaufnahme hochladen. Sobald der Auftrag fertig ist, TXT oder HTML herunterladen.
   OneDrive-/SharePoint-Freigaben sind für diesen ersten Upload nicht nötig.

Die ausführliche Anleitung mit Erfolgskontrollen und Hilfe bei typischen Fehlern:
**[Getting Started – bis zur ersten Transkription](docs/getting-started.md)**.

## Konfiguration

Betreiberoptionen stehen in `.env` im Projektverzeichnis. Nach Änderungen
`docker compose up -d` ausführen, damit die Container mit den neuen Werten erstellt
werden. `docker compose restart` allein übernimmt keine geänderte Umgebung.
Nach Änderungen an Domain oder Zertifikaten `./start.sh` verwenden und DNS,
Zertifikatsvertrauen sowie Entra-Callbacks ebenfalls anpassen.

### Adresse, Speicherung und Verarbeitung

| Variable | Standard | Bedeutung |
|---|---|---|
| `APP_DOMAIN` | `audio.test` | DNS-Name ohne Protokoll oder Pfad; bestimmt Host-Prüfung, HTTPS-Adresse und Callbacks |
| `PORT` | `443` | HTTPS-Port; ein anderer Port gehört auch in die Entra-Callbacks |
| `IMAGE_PREFIX` | `ghcr.io/dini-it/audio-zu-text` | Registry und Repository-Präfix der drei Anwendungsimages |
| `IMAGE_TAG` | `0.8.1` | Versionskennung der vorgebauten Images |
| `HTTP_PORT` | `80` | Port für die Weiterleitung von HTTP zu HTTPS |
| `BIND_ADDRESS` | `127.0.0.1` | Veröffentlichte Host-Schnittstelle; für einen Server dessen passende IP setzen |
| `CADDY_CONFIG` | `./caddy/Caddyfile` | Lokales TLS; `./caddy/Caddyfile.public` für direkt erreichbares ACME-HTTPS auf TCP 443 |
| `DATA_PATH` | `./data` | Host-Verzeichnis für Aufnahmen und Ergebnisse; Datenbank und Modelle verwenden eigene Docker-Volumes |
| `MAX_UPLOAD_MB` | `500` | Grössenlimit für Uploads und für die dekodierte YouTube-Tonspur in MiB |
| `NOSCRIBE_MODEL` | `large-v3-turbo` | Standardmodell für neue Aufträge; alternativ `small` |
| `NOSCRIBE_MODEL_REPO` | leer | Optionales passendes Modell-Repository statt der geprüften Voreinstellung |
| `JOB_TIMEOUT_SECONDS` | `21600` | Zeitlimit je YouTube-Aufnahme bzw. Transkriptionslauf in Sekunden |

Die beiden Standardmodelle werden mit fixierten Revisionen vorbereitet. Bestehende
Aufträge behalten ihre Modellwahl. Ein eigenes Modell-Repository muss zu
faster-whisper/CTranslate2 passen und ist nicht Teil der Modell-/Lizenzprüfung.
Ein vorgeschalteter Reverse Proxy muss den kanonischen Host weitergeben und die
HTTPS-Verbindung zum mitgelieferten Caddy verifizieren. [HTTPS-Varianten](docs/installation.md#öffentliches-https).

### Automatische Aufbewahrung

Unter **Einstellungen → Aufbewahrung** kann jeder Benutzer eine persönliche Frist
für seine Aufnahmen setzen. Administratoren können dort zusätzlich eine zentrale
Höchstfrist für alle Benutzer festlegen. Gültig sind **1 bis 3650 Tage**; ein leeres
Feld schaltet die jeweilige Regel aus. Sind beide gesetzt, gilt die kürzere Frist.
Die Regeln werden in der Datenbank gespeichert, nicht in `.env`.

**Standard: beide Regeln ausgeschaltet.** Aktivieren oder Ändern einer Frist verlangt
die Bestätigung der endgültigen Löschung und gilt auch für bereits gespeicherte
Aufnahmen. Die Frist beginnt nach Abschluss, Fehler oder bestätigtem Abbruch.
Wartende und laufende Aufträge werden nicht gelöscht. Der bestehende Importer entfernt
abgelaufene Aufträge samt Audio, Transkripten, Vorschauen, Protokollen und
Webhook-Zustellinformationen im Hintergrund. Quelldateien in Microsoft 365,
heruntergeladene Kopien und Backups bleiben erhalten. [Betriebsdetails](docs/operations.md#automatische-aufbewahrung).

### Transkription abbrechen

In der Auftragsansicht **Transkription abbrechen** wählen. Wartende Aufträge werden
sofort aus der Warteschlange genommen; laufende zeigen zunächst **Wird abgebrochen**.
Erst nachdem Worker oder Importer die Verarbeitung beendet haben, erscheint
**Abgebrochen**. Die Originalaufnahme bleibt gespeichert und kann erneut transkribiert
werden; der neue Versuch beginnt von vorne. Bei einem unvollständigen MCP-Dateiimport
die Datei erneut übergeben. [REST](docs/api.md) und [MCP](docs/mcp.md) unterstützen
denselben Abbruch für eigene Aufträge.

### Anmeldung und Geheimnisse

#### Anmeldeart und lokale Konten

| Variable | Standard | Bedeutung |
|---|---|---|
| `AUTH_MODE` | `m365` | Anmeldeart pro Installation. `m365` verwendet Microsoft Entra, `local` verwendet lokale Konten. Bei einer interaktiven Neuinstallation fragt `./start.sh` nach der Auswahl. |
| `LOCAL_ADMIN_USERNAME` | `admin` | Benutzername für das erste lokale Administratorkonto. Die Anmeldung ignoriert Gross- und Kleinschreibung. |
| `LOCAL_BOOTSTRAP_DIR` | `./private/bootstrap` | Verzeichnis auf dem Docker-Host. Compose bindet es im Dienst `migrate` unter `/run/audio-bootstrap` schreibgeschützt ein. |
| `LOCAL_ADMIN_INITIAL_PASSWORD_FILE` | `/run/audio-bootstrap/admin-initial-password` | Pfad **im Container** zur Datei mit dem Initialpasswort. Bei einem eigenen Dateinamen die passende Datei vor dem ersten Start im Hostverzeichnis bereitstellen. |
| `LOCAL_BOOTSTRAP_USER` | `1000:1000` in Compose | UID:GID für `migrate`. Bei einer lokalen Neuinstallation trägt `./start.sh` die UID:GID des aufrufenden Hostbenutzers in `.env` ein, damit er eine private Passwortdatei lesen kann. |

Für ein eigenes Initialpasswort am Standardpfad vor dem ersten Start
`private/bootstrap/admin-initial-password` als einzeilige Datei anlegen. Eine
eigene Passphrase mit 15 bis 128 Zeichen verwenden. Das Verzeichnis auf Modus
`0700` und die Datei auf `0600` setzen. Bei einer frischen lokalen Installation
erzeugt `./start.sh` am Standardpfad ein zufälliges Passwort, sofern die Datei fehlt.

Die Migration speichert die Anmeldeart in der Datenbank. Bestehende
M365-Installationen übernehmen `m365`. Für einen parallelen lokalen Betrieb eine
eigene Installation mit separater Datenbank, Aufnahmespeicher und Schlüsseln verwenden.

#### Datenbank und Anmeldeschlüssel

| Variable | Standard | Bedeutung |
|---|---|---|
| `POSTGRES_PASSWORD` | durch `start.sh` erzeugt | Datenbankpasswort; nach Initialisierung nicht allein durch `.env` rotieren |
| `SECRET_KEY` | durch `start.sh` erzeugt | Schützt Sitzungen und im lokalen Modus auch die Passwortprüfung, Authenticator-Schlüssel und Wiederherstellungscodes. Den ursprünglichen Wert zusammen mit der Datenbank sichern und wiederherstellen. |
| `M365_TOKEN_KEY` | durch `start.sh` erzeugt | Dauerhafter Fernet-Schlüssel für gespeicherte Entra-/Graph-Geheimnisse |
| `M365_TENANT_ID` | leer | Entra-Mandanten-ID, falls Einrichtung über Umgebung erfolgen soll |
| `M365_CLIENT_ID` | leer | ID der eigenen Entra-App |
| `M365_CLIENT_SECRET` | leer | Wert ihres geheimen Clientschlüssels |

Für den M365-Modus empfiehlt sich die verdeckte Ersteinrichtung mit `app.manage configure-entra`.
Gespeicherte Einstellungen haben Vorrang vor den drei `M365_*`-Umgebungswerten.
`.env` und `M365_TOKEN_KEY` zusammen mit den verschlüsselten Daten sicher aufbewahren;
ein verlorener oder ersetzter Schlüssel macht bestehende Geheimnisse unlesbar.
Entra-Rollen und MFA werden im eigenen Mandanten verwaltet.

### Persönliche Darstellung

Unter **Einstellungen → Darstellung** stehen **Hell**, **Dunkel** und **System**
zur Wahl. Die Weboberfläche übernimmt die Auswahl sofort und speichert sie im
Benutzerkonto. Das gilt für lokale Konten und Microsoft Entra.

**System** ist die Voreinstellung. Der Modus folgt auf jedem Gerät dem dort
gewählten Farbschema und reagiert auch bei geöffneter Seite auf einen Wechsel.
Vor der Anmeldung gilt immer **System**.

### Branding

Ohne eigene Vorgaben erscheint **Audio-zu-Text**, ohne Firmenlogo und mit neutralem
Grundlayout. Das Branding gilt für
Anmeldung, Weboberfläche und API-Dokumentation; der Name wird auch per MCP verwendet.

| Variable | Standard | Bedeutung |
|---|---|---|
| `BRAND_NAME` | `Audio-zu-Text` | Anzeigename, maximal 80 Zeichen |
| `BRAND_TAGLINE` | leer | Optionaler Untertitel, maximal 140 Zeichen; Text, kein HTML |
| `BRAND_PRIMARY_COLOR` | `#1f2937` | Hauptfarbe für Markenname und primäre Schaltflächen |
| `BRAND_ACCENT_COLOR` | `#2563eb` | Akzentfarbe für Links und Bedienelemente |
| `BRAND_LOGO` | leer | Einfacher Dateiname des optionalen Logos, beispielsweise `logo.png` |
| `BRANDING_PATH` | `./branding` | Host-Verzeichnis für das Logo, schreibgeschützt im Webcontainer eingebunden |

Beispiel in `.env`:

```dotenv
BRAND_NAME='Meine Organisation'
BRAND_TAGLINE='Audio-zu-Text'
BRAND_PRIMARY_COLOR='#243047'
BRAND_ACCENT_COLOR='#315e9b'
BRAND_LOGO=logo.png
BRANDING_PATH=./branding
```

Das eigene Logo als `branding/logo.png` bereitstellen und dann
`docker compose up -d` ausführen. Erlaubt sind **PNG, JPEG und WebP bis 2 MiB**;
quadratische Bilder passen am besten in den vorgesehenen Platz. Die Datei muss
für den Containerbenutzer (UID 1000) lesbar sein. SVG, externe Bildadressen und
Pfade ausserhalb des Branding-Verzeichnisses werden abgewiesen. Farben als
`'#RRGGBB'` mit Anführungszeichen angeben. Für lesbare Kontraste passt die
Weboberfläche die Helligkeit der Markenfarben je nach Farbschema an.

Das Logo wird beim Start geladen. Nach Ersetzen allein der Datei genügt
`docker compose restart web`; nach Änderung der `.env` ist `up -d` nötig.
Logodateien sind lokale Betreiberkonfiguration und werden nicht in Git, Images
oder das Quellcodearchiv aufgenommen. Dafür ist kein neuer Image-Build nötig.
Die Rechte am Logo bleiben beim jeweiligen Rechteinhaber.

### Dateiimporte und Webhooks

| Variable | Standard | Bedeutung |
|---|---|---|
| `MCP_FILE_HOSTS` | `files.oaiusercontent.com` | Kommagetrennte erlaubte Download-Hosts; optional `*.oaiusercontent.com` für direkte regionale Unterdomains |
| `MCP_FILE_PRIVATE_HOSTS` | leer | Zusätzlich ausdrücklich erlaubte private Download-Hosts; müssen auch in `MCP_FILE_HOSTS` stehen |
| `MCP_FILE_CA_BUNDLE` | leer | CA-Datei im Importer-Container, separat schreibgeschützt einbinden |
| `WEBHOOK_ALLOWED_HOSTS` | leer | Exakte Hostnamen für ausdrücklich erlaubte private HTTPS-Webhookziele |
| `WEBHOOK_CA_BUNDLE` | leer | CA-Datei im Notifier-Container, separat schreibgeschützt einbinden |

TLS-Prüfung bleibt aktiv. Zugangsdaten gehören nicht in Download-URLs oder
öffentlich geteilte Konfigurationen. [MCP-Dateiimporte](docs/mcp.md) und
[Webhooks](docs/api.md) beschreiben Berechtigungen und Verwendung.

### Erweiterte Container-Einstellungen

Die obigen Variablen werden vom mitgelieferten Compose-Manifest aus `.env`
übernommen. Intern sind `POSTGRES_HOST=db`, `POSTGRES_DB=noscribe`,
`POSTGRES_USER=noscribe`, `DATA_DIR=/data`, `TZ=Europe/Zurich` und für den Webdienst
`TRUST_PROXY=true` gesetzt. Der interne PostgreSQL-Port ist `5432`.
Der Worker verwendet `OMP_NUM_THREADS=4` und Cachepfade unter `/models`.
Änderungen daran benötigen eine passende Compose-Override-Datei; ein zusätzlicher
Eintrag in `.env` allein reicht nicht. Bei eigener Datenbank Host, Port, Benutzer,
Datenbank und Dienstabhängigkeiten gemeinsam anpassen. Proxy-Vertrauen nur hinter
dem vorgesehenen, gegen direkten Zugriff geschützten Proxy aktivieren.

## Dokumentation

| Thema | Anleitung |
|---|---|
| Erste Anmeldung und Transkription | [Getting Started](docs/getting-started.md) |
| Lokal installieren, HTTPS, eigener Server | [Installation](docs/installation.md) |
| Microsoft-Anmeldung, Rollen, OneDrive/SharePoint | [Entra und Microsoft 365](docs/entra.md) |
| Uploads, Tokens, Downloads, Webhooks | [REST-API](docs/api.md) |
| KI-Clients, OAuth, lokale Dateien, Modelle | [MCP](docs/mcp.md) |
| Umgebungsvariablen und Branding | [Konfiguration](#konfiguration) |
| Dienste, Datenhaltung und Benutzertrennung | [Architektur](docs/architecture.md) |
| Updates, Sicherung, Wiederherstellung und Überwachung | [Betrieb](docs/operations.md) |
| Änderungen beitragen und Tests ausführen | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Sicherheitsprobleme vertraulich melden | [SECURITY.md](SECURITY.md) |

## Daten und Grenzen

Aufnahmen und Transkripte verbleiben auf dem eigenen Server. Jedes Benutzerkonto
sieht seine eigenen Aufnahmen und Transkripte. Im M365-Modus übernimmt der eigene
Entra-Mandant die Anmeldung und ermöglicht den optionalen Microsoft-Dateiimport.
Ruft ein KI-Client ein Transkript ab, wird dessen Inhalt an diesen Client übertragen.

Die Anwendung hat keinen Transkripteditor und keine automatische Ordnerüberwachung.
Transkriptionen können Fehler enthalten, insbesondere bei Namen und Dialekten.
Wichtige Aussagen anhand der Originalaufnahme prüfen.

## Tests

```sh
docker compose -f compose.test.yaml up --build --abort-on-container-exit --exit-code-from tests
docker compose -f compose.test.yaml down
```

Die Integrationstests verwenden eine getrennte PostgreSQL-Datenbank. Microsoft-Antworten
und der noScribe-Prozess werden kontrolliert ersetzt; es sind keine Entra-Zugangsdaten,
Audiodateien von Benutzern oder Modell-Downloads erforderlich. Ein Test mit echter
Transkription ist separat in [CONTRIBUTING.md](CONTRIBUTING.md) beschrieben.
GitHub Actions führt dieselben Integrationstests und einen Gitleaks-Scan aus.
Auf AMD64 und ARM64 baut die CI zusätzlich den Worker, prüft die installierten
Pakete und transkribiert das mitgelieferte Hörbeispiel sowie einen synthetischen
Dialog mit automatischer Sprechererkennung. Dafür lädt der Container das Modell
`small` in der festgelegten Version herunter.

```sh
docker build --target worker -t audio-zu-text-worker-test .
docker run --rm audio-zu-text-worker-test python -m scripts.check_transcription
```

## Lizenz und Herkunft

Der eigene Projektinhalt steht unter **GNU AGPL 3.0 ausschliesslich**
(`AGPL-3.0-only`): Code, Dokumentation, Skripte und eigene Assets.
Details und Geltungsbereich: [LICENSING.md](LICENSING.md); vollständiger
Lizenztext: [LICENSE](LICENSE).
noScribe und weitere Komponenten behalten ihre eigenen Lizenzen; siehe
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Dies ist ein eigenständiges Projekt
und kein offizieller noScribe- oder Microsoft-Dienst.

Jeder Docker-Build enthält ein Archiv seines Projektquellcodes. Der Link
«Quellcode · AGPL-3.0» im Seitenfuss stellt es über `/source` bereit – auch bei
privaten Installationen ohne öffentlichen GitHub-Zugang.

Änderungen: [CHANGELOG.md](CHANGELOG.md). Für Maintainer:
[Releases erstellen](docs/releasing.md).

## Sponsor

Die Entwicklung wird von [dini-IT](https://dini-it.ch) unterstützt.
