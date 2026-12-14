<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Sicherheitsprobleme melden

Bitte mögliche Schwachstellen vertraulich über GitHubs **Report a vulnerability**
im Bereich **Security** dieses Repositorys melden.

Hilfreich sind betroffener Commit/Version, Reproduktionsschritte mit synthetischen
Daten, erwartetes und beobachtetes Verhalten sowie die vermutete Auswirkung.
Keine Passwörter, API-Tokens, Sitzungscookies, echten Aufnahmen oder Transkripte mitsenden.
Bis zur Abstimmung keine Details in einem öffentlichen Issue veröffentlichen.

## Unterstützter Stand

Sicherheitskorrekturen werden auf `main` vorbereitet. Für ältere Commits gibt es
keine getrennten Wartungszweige. Betreiber sollten einen getesteten Stand verwenden
und Aktualisierungen von Anwendung, Images, Bibliotheken und Modellen verfolgen.
Die erste Beta hat keine langfristige Wartungszusage. Die [Sicherheitsbewertung](docs/security-review.md)
beschreibt den Paketabgleich und die Prüfung der Sprechermodelle.

## Betriebsgrenzen

- Microsoft Entra und zugewiesene App-Rollen sind Voraussetzung für den Benutzerzugang.
- Benutzertrennung gilt in den App-Schnittstellen. Server-/Datenbankadministratoren
  können gespeicherte Inhalte technisch lesen.
- TLS endet am Reverse Proxy; interne Dienste dürfen nicht direkt öffentlich erreichbar sein.
- Secrets, Originalaufnahmen, Transkripte, Backups und private Zertifikate gehören nicht ins Repository.
- Ein bestandener Test- oder Secret-Scan ist keine vollständige Sicherheitsprüfung.
