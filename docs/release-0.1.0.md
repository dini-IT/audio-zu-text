<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.1.0

Der erste stabile Quellcode-Release übernimmt die in Beta 3 getestete Anwendung.
Audio-zu-Text transkribiert auf dem eigenen Server mit noScribe 0.8.
Die Microsoft-Entra-Anmeldung ordnet Aufnahmen und Transkripte ihrem Besitzer zu.

## Funktionen

- Die Weboberfläche zeigt Warteschlangenposition, geschätzte Wartezeit, Fortschritt und Live-Text. Eigene Aufträge lassen sich abbrechen. Fertige Transkripte stehen als TXT und HTML zum Download bereit.
- Das Standardmodell ist `large-v3-turbo`. Über MCP lässt sich für einzelne Aufträge auch `small` auswählen.
- Persönliche Aufbewahrungsfristen und eine zentrale Höchstfrist sind optional. Bei der Installation ist die automatische Löschung ausgeschaltet.
- OneDrive und SharePoint, eine REST-API mit Webhooks und ein MCP-Server ergänzen den Datei-Upload. Logo, Name und Farben sind konfigurierbar.

## Installation und Upgrade

Für eine neue Installation dem [Getting Started](getting-started.md) folgen. Für ein Upgrade neue Uploads pausieren, laufende Aufträge beenden lassen und Datenbank, Aufnahmen sowie Konfiguration [gemeinsam sichern](operations.md#konsistentes-backup).

Von **Beta 3** bleiben Anwendungscode und Datenbankschema `006` gleich. Auf einem bestehenden Git-Checkout mit Trixie den Release-Tag auschecken und die Dienste neu bauen:

```sh
git fetch --tags origin
git switch --detach v0.1.0
./start.sh
docker compose ps
```

Von **Beta 2** führt der Start zusätzlich die Migration auf Schema `006` aus. Wer noch PostgreSQL auf **Bookworm** betreibt, folgt vor dem Start der [Anleitung zum Wechsel auf Trixie](upgrading-trixie.md). Sie beschreibt den logischen Export und die Wiederherstellung auf einem neuen Volume.

## Geprüfter Umfang

Auf zwei unabhängigen Linux-Installationen wurde der Beta-3-Funktionsstand mit gesicherter Datenbank, vorhandenen Aufnahmen und Microsoft-Anmeldung getestet. Auf beiden Installationen lieferte der Web-Upload einer künstlichen deutschen Sprachaufnahme mit `large-v3-turbo` den gesprochenen Wortlaut. TXT und HTML wurden heruntergeladen und geprüft. Auf einer Installation ergab derselbe Test über das MCP-Plugin denselben Wortlaut und Zeitstempel wie über die Weboberfläche.

Die kurzen Sprachproben prüfen den Verarbeitungsweg. Messungen zu Dauerlast und Transkriptionsqualität bei anderen Sprachen stehen aus. Die [Sicherheitsbewertung](security-review.md) dokumentiert befristete Ausnahmen für Abhängigkeiten des CPU-Workers bis zum 31. Januar 2027.

Der Release umfasst den Quellcode unter AGPL-3.0-only, Validierungsberichte und SHA-256-Prüfsummen. Die Lizenzhinweise für Drittkomponenten und Modelle stehen in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
