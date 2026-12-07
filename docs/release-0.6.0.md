<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.6.0

## Benutzerübersicht

Unter **Administration** können Administratoren nach Anzeigenamen oder Benutzernamen suchen. Die Liste zeigt 25 Konten pro Seite. Zu jedem Konto sind Rolle, Zugriffsstatus, Erstellungsdatum und letzte Webanmeldung sichtbar. Lokale Konten erscheinen bereits vor der ersten Anmeldung. Bei M365 umfasst die Liste die in der Installation erfassten Konten des eigenen Mandanten.

Administratoren können Konten in der Übersicht sperren und wieder freigeben. Suche und Seite bleiben dabei erhalten. Persönliche Aufnahmen und Transkripte sind weiterhin ihrem jeweiligen Konto zugeordnet.

## Installation und Upgrade

Für eine Neuinstallation den Tag `v0.6.0` auschecken und die gewünschte Anmeldeart einrichten. [Erste Schritte](getting-started.md)

- **Von v0.5.0** verwendet v0.6.0 dasselbe Datenbankschema `008`. Vor dem Update Datenbank, Aufnahmen, Konfiguration und Schlüssel gemeinsam sichern. Den Release mit der bestehenden Konfiguration starten. [Betriebsanleitung](operations.md#update)
- **Von v0.4.0 mit M365** zuerst die Entra-Vorprüfung gegen Schema `006` mit dem neuen Web-Image ausführen. Nach dem Backup migriert das Update direkt auf `008`. [Vorprüfung und Wartungsablauf](operations.md#upgrade-von-schema-006-auf-008)

Nach dem Start die M365-Anmeldung und die Benutzerübersicht mit einem Administratorkonto prüfen. Eine vorhandene Aufnahme öffnen und ihr Transkript mit einem bereits vor dem Update gültigen persönlichen Token abrufen.
