<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.2.0

## YouTube per Link transkribieren

Im Reiter **YouTube** der Transkriptionsansicht genügt der Link zu einem einzelnen, ohne Anmeldung abspielbaren Video. Das funktioniert auch mit archivierten Gottesdiensten. Über MCP steht dafür das Werkzeug `transcribe_youtube` zur Verfügung. [MCP-Anleitung](mcp.md)

Bei einem laufenden Stream beginnt die Aufnahme, sobald ein Worker den Auftrag übernimmt. Der Modus **Nach Streamende** zeichnet bis zum Ende auf und erstellt danach das Transkript. Bei **Live-Vorschau** erscheint bereits während der Aufnahme Text. In beiden Fällen stehen am Ende TXT und HTML bereit. Ein laufender Stream belegt einen Worker. Die konfigurierten Grössen- und Zeitlimits gelten auch hier.

Der Worker lädt die Tonspur über HTTPS. Der eingeschränkte Mediendecoder erhält die Daten über eine Pipe, ohne eigene Netzwerkprotokolle oder XML-Parser. Fehlt dem Live-Index die Schlussmarkierung, prüft der Worker den Endstatus und das letzte empfangene Segment.

## Installation und Upgrade von 0.1.1

Für eine neue Installation dem [Getting Started](getting-started.md) folgen. Vor einem Upgrade aktive Aufträge abschliessen lassen und Datenbank, Aufnahmen und Konfiguration sichern. [Betrieb und Sicherung](operations.md#konsistentes-backup)

```sh
git fetch --tags origin
git switch --detach v0.2.0
./start.sh
docker compose ps
```

Das Upgrade verwendet Datenbankschema `006` und noScribe 0.8. Der Worker benötigt ausgehenden HTTPS-Zugriff auf YouTube und dessen Medienserver. Nach dem Update ein öffentlich abspielbares Video einreichen und den fertigen TXT- oder HTML-Export öffnen. Für bestehende Installationen auf PostgreSQL unter Bookworm gilt die [Trixie-Upgrade-Anleitung](upgrading-trixie.md).

## Geprüfter Funktionsumfang

Eine archivierte deutschsprachige Predigt von 35 Minuten und 52 Sekunden lieferte dieselben 3’843 Wörter wie das Referenztranskript. Zwei parallele Testaufträge zeichneten denselben öffentlichen Gottesdienst ab dem Einstieg bis zum natürlichen Ende auf. Erster Vorschautext erschien nach 30 Sekunden. Beide Endtranskripte enthielten dieselben 2’034 Wörter.

Das Release enthält Quellcode, CI-Prüfberichte und SHA-256-Prüfsummen. Die dokumentierten Sicherheitsbefunde und befristeten Audit-Ausnahmen sind in der [Sicherheitsbewertung](security-review.md) beschrieben.
