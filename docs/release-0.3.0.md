<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.3.0

«Meine Aufnahmen» zeigt standardmässig die zehn neuesten Aufnahmen. Über **Aufnahmen pro Seite** lassen sich auch 25, 50 oder 100 Einträge anzeigen. Das Dropdown **Seite** springt direkt zur gewünschten Ergebnisseite, «Zurück» und «Weiter» blättern schrittweise.

Eine neue Suche oder ein Wechsel der Seitengrösse öffnet Seite 1. Die automatische Aktualisierung behält die ausgewählte Seite bei, solange sie noch Ergebnisse enthält. Bei zehn oder weniger Treffern und der Standardgrösse zeigt die Auswahl «1 von 1».

## Installation und Upgrade von 0.2.1

Für eine Neuinstallation dem [Getting Started](getting-started.md) folgen. Vor einem Upgrade laufende Aufträge abschliessen lassen und [Datenbank, Aufnahmen und Konfiguration sichern](operations.md#konsistentes-backup). Im bestehenden Checkout den Release-Tag auswählen und die Dienste aktualisieren.

```sh
git fetch --tags origin
git switch --detach v0.3.0
./start.sh
docker compose ps
```

Das Datenbankschema bleibt auf Version `006`. Zur Funktionsprüfung «Meine Aufnahmen» mit mindestens elf eigenen Aufnahmen öffnen. Bei zehn Aufnahmen pro Seite auf Seite 2 wechseln und prüfen, ob dort die älteren Einträge erscheinen.
