<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Releases erstellen

Audio-zu-Text veröffentlicht zunächst **Quellcode-Releases**. Container-Images und
Modellgewichte werden nicht als Release-Assets weiterverteilt. Ein Commit auf
`main` ist noch kein Release; laufende Installationen werden nicht automatisch aktualisiert.

## Prüfen

1. Version in `VERSION`, [Changelog](../CHANGELOG.md) und Release-Notizen abstimmen.
2. Alle fünf GitHub-Prüfungen am exakten Kandidaten bestehen lassen:
   `Integration tests`, `Worker CPU build`, `Secret scan`, `Code quality` und `Container scan`.
3. `python3 scripts/check_licenses.py` und `git diff --check` ausführen.
   Drittmaterial und Modellrevisionen in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)
   prüfen; ursprüngliche Lizenztexte und Namensnennungen erhalten.
4. Die tatsächlich installierten Abhängigkeiten und ihre CI-Prüfberichte sichern.
   [Sicherheitsausnahmen](security-review.md) sind paket-, versions- und
   meldungsgebunden und zeitlich begrenzt. Neue Funde nicht pauschal ausblenden.
5. Bei Änderungen der nativen Audio-Laufzeit echte Inferenz einschliesslich
   Sprechererkennung testen. Live-Prüfungen von Entra und Integrationen getrennt
   von automatisierten Tests dokumentieren; [Referenzbericht](installation-test.md).
6. Öffentliches Quellcodeangebot des tatsächlich gebauten Standes prüfen.
   Geheimnisse, Betreiberlogos, Aufnahmen und Sicherungen dürfen nicht im Archiv liegen.

## Verpacken und veröffentlichen

1. Aus dem freigegebenen Kandidaten ein Quellenarchiv ausserhalb des Quellbaums erzeugen:

   ```sh
   python3 scripts/build_source_archive.py --output ../audio-zu-text-source.tar.gz
   ```

2. Archivdateien mit dem freigegebenen Dateibaum vergleichen und SHA-256-Prüfsummen
   erstellen. Zu den Prüfberichten gehören `application-dependencies.json`,
   `worker-dependencies.json`, die zugehörigen Auditberichte und `ffmpeg-build.txt`.
   Zusätzlich die drei OS-Stücklisten aus dem CI-Artefakt `container-scan` als
   einzelne Release-Dateien mit ihren ursprünglichen Namen beilegen
   (`web.os.cdx.json`, `mcp.os.cdx.json`, `worker.os.cdx.json`) und in die
   Prüfsummen aufnehmen. Die wöchentliche Prüfung liest diese Dateien.
3. Einen eindeutigen Versions-Tag am geprüften Commit erstellen. Bestehende
   veröffentlichte Tags nicht nachträglich auf anderen Code verschieben.
4. GitHub-Release mit Installationsweg, Änderungen, Upgradehinweisen und bekannten
   Grenzen verfassen. Betas ausdrücklich als **Pre-release** kennzeichnen.
5. Quellenarchiv, Prüfberichte und Prüfsummen beilegen. Keine internen
   Betriebsnotizen, privaten Sicherungen oder Zugangsdaten anhängen.
6. Nach Veröffentlichung Repository, Tag, Release und Downloads ohne Anmeldung prüfen.

## Repository-Schutz

`main` benötigt Pull Requests und die bisherigen drei erfolgreichen CI-Prüfungen. Nach Einführung die beiden
neuen Statusnamen `Code quality` und `Container scan` als Pflichtprüfungen ergänzen.
Force-Pushes und Branch-Löschung bleiben gesperrt. Dependabot und vertrauliche
Sicherheitsmeldungen sollen aktiviert sein. Sicherheitsprobleme gemäss
[SECURITY.md](../SECURITY.md) behandeln; Produktionsgeheimnisse werden für CI nicht benötigt.

Die erste öffentliche Beta beginnt mit einem bereinigten Quellstand. Frühere
interne Entwicklung bleibt separat privat archiviert. Alte interne Arbeitszweige
nicht in die öffentliche Historie übernehmen. Bei Migrationen sämtliche Git-
Referenzen berücksichtigen; ein bereinigtes aktuelles README allein entfernt
keine Daten aus früheren Commits oder Pull-Request-Referenzen.

Ein Secret-Scan beweist keine vollständige Abwesenheit vertraulicher Daten.
Versehentlich veröffentlichte Zugangsdaten zuerst widerrufen und anschliessend
nach einem abgestimmten Verfahren aus der Historie entfernen.
