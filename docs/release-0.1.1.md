<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.1.1

Der Patch aktualisiert im Worker `filelock` auf 4.3.3 und CustomTkinter auf 6.0.0.
Die Webanwendung verwendet Flask-WTF 1.3.0 und der Datenbankzugriff psycopg 3.3.9.
GitHub Actions verwendet für die Prüfberichte `actions/upload-artifact` 7.0.2.
Transkriptionsengine und Datenbankschema bleiben bei noScribe 0.8 und Schema `006`.

## Installation und Upgrade

Für eine Neuinstallation dem [Getting Started](getting-started.md) folgen.
Für ein Upgrade von 0.1.0 oder Beta 3 die Warteschlange auslaufen lassen und
[Datenbank, Aufnahmen und Konfiguration sichern](operations.md#konsistentes-backup).
Im bestehenden Trixie-Checkout alle Dienste aus dem Release-Tag neu bauen:

```sh
git fetch --tags origin
git switch --detach v0.1.1
./start.sh
docker compose ps
```

Danach eine kurze bekannte Sprachaufnahme hochladen und den TXT-Export mit dem
gesprochenen Wortlaut vergleichen. Ältere Installationen mit PostgreSQL auf
Bookworm benötigen die [Anleitung zum Wechsel auf Trixie](upgrading-trixie.md).

## Verarbeitung fremder Dateien

Web-, REST-, MCP- und Microsoft-365-Importe prüfen die Dauer mit einem eigenen
FFmpeg-Build aus den signierten Debian-Quellen. Der Leser enthält die acht
benötigten Container-Demuxer und öffnet Eingaben über einen Dateideskriptor.
Netzwerk, XML-Bibliothek und Manifest-Demuxer sind beim Build ausgeschaltet.
Vor jedem noScribe-Aufruf entsteht aus der ersten Audiospur eine neue Mono-WAV
(16 kHz, 16 Bit). Das gilt auch für Wiederholungen alter Aufträge. Originaldateien
bleiben für den Download erhalten. Die Dauergrenze beträgt 24 Stunden. Pro
gleichzeitigem Auftrag benötigt die temporäre WAV etwa 115 MB pro Stunde.

## Native Sicherheitsbefunde

Dieser Release trennt den Uploadpfad vom betroffenen XML-Parser (CVE-2026-6653).
Die ONNX-Telemetrie ist ab dem Start des Workers deaktiviert. Das schliesst den
bei gewöhnlichen Aufträgen beobachteten ausgehenden TLS-Pfad (CVE-2026-115490).
Für den TLS-Serverbefund (CVE-2026-116375) wurde im Worker kein entsprechender
Dienst festgestellt. Debian-libxml2 und das im ONNX-Wheel enthaltene Mbed TLS
sind weiterhin von Paketmeldungen betroffen. Die Massnahmen gelten für die
beschriebenen Anwendungspfade. [Untersuchung der Containerbefunde](https://github.com/dini-IT/audio-zu-text/pull/15)

Für OpenSSL gilt im Image mindestens `3.5.10-1~deb13u1`, für libzstd1
`1.5.7+dfsg-1+deb13u1`. Die [Sicherheitsbewertung](security-review.md)
dokumentiert die befristeten Ausnahmen des Python-Audits. Der Release umfasst
den Quellcode unter AGPL-3.0-only, die CI-Prüfberichte und SHA-256-Prüfsummen.
