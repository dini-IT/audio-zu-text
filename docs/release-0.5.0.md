<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.5.0

## Lokale Anmeldung mit Authenticator

Neue Installationen können lokale Benutzerkonten verwenden. Mit `AUTH_MODE=local ./start.sh` wird das erste Administratorkonto eingerichtet. Das Initialpasswort ist 48 Stunden gültig und muss beim ersten Login geändert werden. Anschliessend den QR-Code mit der Authenticator-App scannen oder den Einrichtungsschlüssel manuell eingeben, den sechsstelligen Code bestätigen und die acht Wiederherstellungscodes sichern. [Erste Anmeldung](getting-started.md#lokalen-admin-einrichten)

Administratoren können weitere lokale Konten anlegen. Für lokale Administratoren ist MFA verpflichtend, für Standardbenutzer optional. Jedes Konto hat seinen eigenen Bereich für Aufnahmen und Transkripte. Lokale Konten können die Weboberfläche und persönliche REST-Tokens verwenden. Die Microsoft-Dateiintegration und die MCP-Anmeldung benötigen den M365-Modus. [Konfigurationsparameter](../README.md#anmeldeart-und-lokale-konten)

## Upgrade von v0.4.0 mit Microsoft Entra

Das Upgrade migriert die Datenbank von Schema `006` auf `008`. Bestehende Installationen behalten den M365-Modus. Die Zuordnung von Aufnahmen und Transkripten bleibt an der bisherigen Konto-ID. Bereits gültige M365-Websitzungen und persönliche API-Tokens können weiterverwendet werden.

1. Den Tag `v0.5.0` auschecken und mit dem neuen Web-Image die lesende Entra-Vorprüfung gegen Schema `006` ausführen. Mehrdeutige Identitäten vor der Migration klären. [Vorprüfung und Wartungsablauf](operations.md#upgrade-von-schema-006-auf-008)
2. Laufende Aufträge abschliessen lassen, Schreibzugriffe stoppen und Datenbank, Aufnahmen, Konfigurationsschlüssel und TLS-Konfiguration gemeinsam sichern. [Konsistentes Backup](operations.md#konsistentes-backup)
3. Die Dienste mit dem neuen Stand starten und ihre Bereitschaft mit `docker compose ps` prüfen. Vor der Freigabe eine M365-Anmeldung durchführen, aus einer bestehenden Sitzung eine bekannte Aufnahme öffnen und ihr Transkript mit einem bereits vorhandenen persönlichen Token abrufen.

Die Anmeldeart wird pro Installation festgelegt. Für den Parallelbetrieb beider Modi werden getrennte Installationen benötigt. Für eine Rückkehr zu v0.4.0 die bisherigen Images zusammen mit dem konsistenten Backup wiederherstellen. [Wiederherstellung](operations.md#wiederherstellung)
