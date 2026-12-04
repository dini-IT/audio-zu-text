<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.1.0-beta.3

## Neu seit Beta 2

- **Warteschlange.** Auftragsliste, Detailansicht, REST und MCP zeigen die Position eines wartenden Auftrags. Sobald genügend Vergleichsdaten vorliegen, erscheint eine geschätzte Zeitspanne bis zum Start. Bei ausstehendem Dateiimport wird die Position nach dem Import bestimmt.
- **Abbrechen.** Eigene wartende Aufträge lassen sich sofort aus der Warteschlange nehmen. Bei laufender Verarbeitung zeigt die App zunächst „Wird abgebrochen“. Sobald die Verarbeitung beendet ist, erscheint „Abgebrochen“. Die bereits gespeicherte Originalaufnahme kann erneut von vorne transkribiert werden. Auch REST und MCP unterstützen den Abbruch.
- **Aufbewahrung.** Unter *Einstellungen → Aufbewahrung* können Benutzer eine persönliche Frist und Administratoren eine Höchstfrist für alle festlegen. Beide sind anfangs ausgeschaltet. Möglich sind 1 bis 3650 Tage. Sind beide Fristen gesetzt, gilt die kürzere.
- **noScribe 0.8.** Der CPU-Worker verwendet den offiziellen Release 0.8. `large-v3-turbo` ist das Standardmodell. Für eine schnellere Verarbeitung kann ein MCP-Client `small` auswählen.

## Bestehende Installation aktualisieren

1. Neue Aufträge pausieren, wartende und laufende Aufträge auslaufen lassen und eine konsistente Sicherung von Datenbank, Dateien und Konfiguration erstellen. [Sicherungsanleitung](operations.md#konsistentes-backup)
2. **Bei Beta 1 auf Bookworm** zuerst den dokumentierten Wechsel der PostgreSQL-Datenbank auf Trixie durchführen. [Upgrade von Bookworm](upgrading-trixie.md)
3. **Ab Beta 2 auf Trixie** den Tag holen, auschecken und alle Anwendungsdienste aus diesem Stand neu bauen und starten:

   ```sh
   git fetch --tags origin
   git switch --detach v0.1.0-beta.3
   ./start.sh
   docker compose ps
   ```

   Beim Start ergänzt Migration `006` die Aufbewahrungsfristen und Abbruchzustände. Für einen Rückwechsel auf Beta 2 die Sicherung von vor der Migration zusammen mit dem früheren Anwendungsstand wiederherstellen.
4. Eine kurze Testaufnahme transkribieren. Vor dem Aktivieren einer Frist prüfen, welche bereits gespeicherten Aufnahmen darunterfallen.

Die Frist läuft ab Abschluss, Fehler oder bestätigtem Abbruch. Nach Ablauf entfernt die App den Auftrag einschliesslich Audio, Transkript, Vorschau, Protokollen und Webhook-Zustellinformationen endgültig. Wartende und aktive Aufträge bleiben erhalten. Für Backups, heruntergeladene Kopien und Quelldateien in Microsoft 365 gelten deren eigene Aufbewahrungsregeln. [Konfiguration](../README.md#automatische-aufbewahrung)

## Neu installieren

Die [Einstiegsanleitung](getting-started.md) führt von der Installation des Release-Tags bis zur ersten Transkription. Sie beschreibt auch HTTPS und die erforderliche Microsoft-Entra-Anmeldung.

## Prüfung und Downloads

Mit künstlicher Sprache wurden beide Modelle lokal unter noScribe 0.8 geprüft, einschliesslich Live-Text, Prozentanzeige und automatischer Sprechererkennung mit `small`. Beim Abbruch eines laufenden Testauftrags endeten die drei zugehörigen Prozesse. Das Original blieb erhalten.

Das Quellenarchiv enthält ein Dateimanifest. Zum Release gehören ausserdem die SHA-256-Prüfsummen und ein Validierungsarchiv mit den CI-Ergebnissen, Abhängigkeitsinventaren und Auditberichten. Die dokumentierten befristeten Ausnahmen für den Inferenz-Worker und die Grenzen der Betriebsprüfung sind in der [Sicherheitsbewertung](security-review.md) und im [Installationstest](installation-test.md) beschrieben.

Der eigene Projektinhalt steht unter AGPL-3.0-only. [Lizenzen und Namensnennungen der Drittkomponenten](../THIRD_PARTY_NOTICES.md)
