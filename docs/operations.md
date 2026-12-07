<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Betrieb

## Zustand und Grenzen der Überwachung

```sh
docker compose ps
docker compose logs --tail=100 web mcp worker importer notifier
```

`/healthz` prüft die Datenbank-Erreichbarkeit des Webdiensts. Compose prüft auch MCP,
Caddy sowie die Heartbeats von Worker, Importer und Notifier. Der erste Modell-Download
kann längere Zeit dauern. Die Integrationstests ersetzen die Inferenz; eine fehlerfreie
Testsuite bestätigt nicht, dass Modelle auf der Zielhardware geladen werden können.

**Docker Compose startet einen nur als `unhealthy` markierten Container nicht automatisch
neu.** `restart: unless-stopped` greift bei beendeten Prozessen. Eine externe Überwachung,
Alarmierung oder ein kontrollierter Neustartmechanismus muss separat eingerichtet werden.
Ein auf einer Betreiberinstallation vorhandener Watchdog ist nicht Teil dieses Repositories.

## Automatische Aufbewahrung

Die persönliche Frist und die zentrale Administrator-Höchstfrist werden unter
**Einstellungen → Aufbewahrung** gesetzt. Beide sind nach Installation und Migration
ausgeschaltet. Ein leeres Feld deaktiviert nur die jeweilige Regel; die andere gilt
weiter. Sind beide gesetzt, gilt das Minimum. Änderungen gelten auch für vorhandene
Aufträge; vor Aktivierung die gewünschte Datenaufbewahrung klären.

Der vorhandene `importer` prüft ungefähr einmal pro Minute bis zu 20 abgelaufene
Aufträge. Ein laufender Download oder eine grössere Bereinigung kann den nächsten
Durchlauf verzögern. Die Frist beginnt mit `finished_at` nach Abschluss, Fehler oder
bestätigtem Abbruch; wartende und aktive Aufträge werden nicht gelöscht. Audio,
Transkripte, Vorschauen, Protokolle, Auftragsmetadaten und Webhook-Zustellinformationen
werden zusammen entfernt. Ein fehlendes Dateiverzeichnis verhindert die Bereinigung
verbliebener Datenbankeinträge nicht. Bei Dateifehlern wird später erneut versucht;
Warnungen stehen in `docker compose logs importer`.

Die Regel entfernt keine Quelldateien in Microsoft 365, heruntergeladenen Kopien
oder Backups. Für Sicherungen ist eine eigene Aufbewahrung nötig. Wiederhergestellte
Backups enthalten auch die damaligen Regeln: vor dem Start des Importers prüfen,
ob dadurch bereits abgelaufene Aufnahmen gelöscht werden sollen.

## Update

**Beim ersten Wechsel von Bookworm zu Trixie zuerst die
[gesonderte Upgrade-Anleitung](upgrading-trixie.md) befolgen.** Sie migriert die
Datenbank über einen Dump in ein neues Volume und erhält die alte Datenbank als Rückfallstand.

1. Hinweise in [CHANGELOG.md](../CHANGELOG.md) lesen und einen getesteten Commit/Tag wählen.
2. `APP_DOMAIN` in `.env` ausdrücklich auf den eigenen Host setzen; der Standard ist `audio.test`.
3. Aufträge auslaufen lassen und ein konsistentes Backup erstellen.
4. Den gewünschten Quellstand auschecken und `./start.sh` ausführen.
5. Dienste, Anmeldung, Upload, Downloads und verwendete Integrationen prüfen.

Migrations- und Backfill-Dienste laufen vor dem Start der Anwendung. Die vorherige
Image-Version und das Backup aufbewahren. Ein Code-Rollback allein macht Datenbank-
Migrationen nicht rückgängig; Schema und Anwendung müssen zusammenpassen.

## Konsistentes Backup

Uploads zunächst organisatorisch pausieren und laufende Verarbeitung auslaufen lassen.
Alle Dienste stoppen, die Aufträge, Dateien oder Zustellstatus verändern:

```sh
docker compose stop web mcp worker importer notifier
mkdir -p backups
chmod 700 backups
umask 077
docker compose exec -T db pg_dump -U noscribe -d noscribe -Fc > backups/noscribe.dump
```

Danach mit dem eigenen Backup-Werkzeug sichern:

- den tatsächlichen Ordner aus `DATA_PATH` (Standard `data/`),
- `.env`, insbesondere `M365_TOKEN_KEY` und die Sitzungsschlüssel,
- `tls/` und bei ACME die Caddy-Volumes,
- Datenbankdump, Commit-ID und eingesetzte Image-IDs.

Backups enthalten Audio, Transkripte und Geheimnisse. Verschlüsselt, getrennt vom
Repository und mit beschränktem Zugriff aufbewahren. Anschliessend:

```sh
docker compose up -d
```

## Wiederherstellung

Zuerst auf einem isolierten Ziel testen, ohne veröffentlichte App-Ports oder laufende
Worker. Passenden Quellstand, `.env`, Zertifikate und Datenordner wiederherstellen.
Nur PostgreSQL starten und den Dump in eine **leere** Datenbank einspielen:

```sh
docker compose up -d db
# Auf den Status „healthy“ warten: docker compose ps db
docker compose exec -T db pg_restore -U noscribe -d noscribe --no-owner < backups/noscribe.dump
```

Kein `--clean` gegen eine vorhandene Produktionsdatenbank verwenden. Erst nach
Prüfung von Schema, Schlüsseln, Datenordner und Dateirechten die übrigen Dienste
starten. Auf Linux benötigen App-Container (UID 1000) Schreibzugriff auf `DATA_PATH`.
Anmeldung, Auftragsanzahl, Stichproben der Originale und Transkripte prüfen.

`docker compose down` erhält die benannten Volumes. **`docker compose down -v`
löscht sie** und ist kein normaler Update- oder Backup-Schritt.

## Lokales Zertifikat erneuern

```sh
sh scripts/create_local_certificate.sh --renew
# Dem neu erzeugten Zertifikat gezielt im lokalen Zertifikatsspeicher vertrauen.
docker compose up -d --force-recreate caddy
```

Im öffentlichen ACME-Modus erneuert Caddy seine Zertifikate selbst. Bei vorgeschaltetem
Proxy die Erneuerung an beiden HTTPS-Endpunkten berücksichtigen.

## Quellcodeangebot der betriebenen Version

Der Seitenfuss verlinkt auf `/source`. Der Download enthält den Projektquellcode
des Docker-Builds, Build-/Installationsdateien, Dokumentation und Lizenzhinweise.
Eine Anmeldung oder ein GitHub-Konto ist dafür nicht erforderlich.

Nach einem Update den Download öffnen und die `SOURCE_MANIFEST.json` prüfen.
Bei einem eigenen Fork oder Änderungen die Images neu bauen. Zusätzliche
Quellverzeichnisse müssen in `scripts/build_source_archive.py` erfasst sein.
Keine Geheimnisse im Quellcode speichern: Die Archiv-Auswahl schliesst typische
Betriebsdateien aus, kann aber eingebettete Passwörter in Python-Dateien nicht erkennen.
Direkte Containeränderungen und Bind-Mounts benötigen ein entsprechend angepasstes
Quellcodeangebot. Ein fehlendes Archiv ergibt HTTP 503 und muss behoben werden.

Bereits laufende ältere Installationen erhalten diese Funktion erst nach einem
geprüften Update. Die Veröffentlichung eines neuen GitHub-Releases aktualisiert
keine vorhandene Installation automatisch.

<a id="upgrade-von-schema-006-auf-007"></a>

## Upgrade von Schema 006 auf 008

Migration `007` trennt die Entra-Anmeldeidentität vom Benutzerkonto. Migration
`008` speichert die Anmeldeart der bestehenden Installation als `m365`.
Die Entra-Anmeldung verwendet weiterhin Mandanten-ID und Objekt-ID. Konten,
Aufträge, Aufbewahrungsfristen und Dateipfade behalten ihre bisherigen IDs.
Eine Änderung der E-Mail-Adresse wirkt sich nur auf die Anzeige aus.

1. Vom neuen Checkout aus die Vorprüfung gegen die Datenbank auf Stand 006
   starten. Der Befehl liest den Bestand in einer schreibgeschützten Transaktion.

   ```sh
   docker compose build web
   docker compose run --rm --no-deps web python -m app.manage check-entra-upgrade
   ```

2. Bei ungültigen oder mehrdeutigen Identitäten die gemeldeten Konto-IDs prüfen,
   bevor das Update beginnt. Widerspricht nur eine Microsoft-Dateiverbindung dem
   Eigentümer, verwirft die Migration deren gespeicherten Zugang. Nach Klärung
   der Zuordnung verbindet die berechtigte Person ihr Microsoft-Konto erneut.
3. Neue Aufträge pausieren, laufende Aufträge abschliessen lassen und alle
   Schreibzugriffe stoppen. Datenbank, Aufnahmedaten und Konfigurationsschlüssel
   gemeinsam sichern. Danach mit den neuen Images migrieren. Die Migration
   wiederholt die Zuordnungsprüfung innerhalb ihrer Transaktion.
4. Vor der Wiederfreigabe mit einer bestehenden Sitzung eine bekannte Aufnahme
   öffnen und mit einem bestehenden persönlichen Token das Transkript abrufen.
   Ein zweites Konto muss für dieselbe Auftrags-ID einen Fehler erhalten.
   Abgelaufene Datei-Upload-Freigaben können mit demselben Idempotenzschlüssel
   neu angefordert werden.
5. Scheitert die Prüfung im Wartungsfenster, den gesicherten Stand mit den
   bisherigen Images wiederherstellen. Sobald wieder Schreibzugriffe erlaubt
   sind, zuerst die inzwischen entstandenen Daten sichern und abgleichen.

Beim Mitarbeiteraustritt zuerst das Konto in der Administration von Audio-zu-Text
sperren, anschliessend das Microsoft-Konto deaktivieren. Die Entra-Objekt-ID
unterscheidet gleichnamige Konten. Die App prüft die Entra-Rollen bei der
Webanmeldung. Eine manuelle Sperre wirkt auch dann, wenn sich die Person
nach ihrem Austritt nie wieder anmeldet. Ein bestätigter Entzug
beider App-Rollen beendet Sitzungen, persönliche Tokens, offene Upload-Freigaben und
Aufträge. Eine spätere gültige Webanmeldung kann dieselbe Konto-ID wieder freigeben.
Eine manuelle Sperre hebt ein Administrator in Audio-zu-Text auf.
