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

## Bekannte Sicherheitsbefunde

Der Medienimport kann beim Prüfen einer hochgeladenen Datei den XML-Parser
erreichen (CVE-2026-6653). Im Worker kann die standardmässig aktive ONNX-Telemetrie
den betroffenen TLS-Client aufrufen (CVE-2026-115490). Für den weiteren
Mbed-TLS-Befund (CVE-2026-116375) wurde im normalen Worker-Betrieb kein
erreichbarer TLS-Server nachgewiesen. Die Python-Abhängigkeitsprüfung erfasst
diese nativen Komponenten nicht. [Untersuchung der Containerbefunde](https://github.com/dini-IT/audio-zu-text/pull/15)

Die [Sicherheitsbewertung](security-review.md) dokumentiert die befristeten
Ausnahmen des Python-Audits. Der Release umfasst den Quellcode unter
AGPL-3.0-only, die CI-Prüfberichte und SHA-256-Prüfsummen.
