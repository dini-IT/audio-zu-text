<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.8.0

## Erste Schritte

Neue Benutzerkonten können auf «Meine Aufnahmen» direkt eine Audiodatei auswählen oder einen YouTube-Link eingeben. Ein mitgeliefertes Hörbeispiel zeigt an drei Zeitmarken, wie Aufnahme und Text zusammengehören. Wer die Einführung überspringt oder den ersten Auftrag einreicht, findet sie später unter «Erste Schritte» wieder.

Im fertigen Transkript lässt sich nach einem Begriff suchen. «Treffer anhören» und die klickbaren Zeitmarken springen zur passenden Stelle in der Aufnahme.

## Installation

Das Release-Archiv entpacken und `./start.sh` starten. Für den eigenen Rechner schlägt der Assistent `https://localhost:8443` vor. Für einen Server im Heimnetz fragt er nach DNS-Namen und LAN-IP. Die Ausgabe enthält die Browseradresse, den Fingerabdruck des Zertifikats und bei lokaler Anmeldung den Pfad zum Initialpasswort. [Homelab-Anleitung](homelab.md)

Compose bezieht die Images `ghcr.io/dini-it/audio-zu-text/web:0.8.0`, `ghcr.io/dini-it/audio-zu-text/mcp:0.8.0` und `ghcr.io/dini-it/audio-zu-text/worker:0.8.0` für Linux AMD64 und ARM64. Beim ersten Start lädt der Worker die Modelle. Für einen eigenen Build steht `./start.sh --source-build` zur Verfügung.

## Upgrade von v0.6.0

1. Laufende Aufträge abschliessen lassen. Datenbank, Aufnahmen, Konfiguration und Schlüssel zusammen sichern. [Betriebsanleitung](operations.md)
2. Den neuen Stand mit dem bisherigen Compose-Projekt, den Datenvolumes und der privaten `.env` starten. Falls ein eigener Compose-Override Image-Namen vorgibt, auch dort die Version prüfen.
3. Migration `009` ergänzt den Einführungsstatus pro Benutzerkonto. Bestandskonten behalten beim nächsten Login die vertraute Ansicht.
4. Unter «Erste Schritte» die Beispieldatei laden, als eigenen Auftrag einreichen und im fertigen Transkript nach «Vertrauen» suchen. Über «Treffer anhören» die Wiedergabe prüfen.
