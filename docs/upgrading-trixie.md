<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Von Bookworm zu Trixie wechseln

Der Entwicklungsstand nach `v0.1.0-beta.1` verwendet Debian 13 (Trixie) für
Anwendungscontainer und Datenbank. Python wird von 3.12 auf 3.14.10 aktualisiert,
PostgreSQL bleibt bei 17. Die [Versionswahl](installation.md#container-basis)
berücksichtigt die Unterstützung durch die nativen Audio-Pakete.
Der veröffentlichte Beta-Tag wird nicht verändert. Neue Installationen auf diesem
Stand brauchen keine Datenmigration; bestehende Installationen folgen diesen Schritten.

## Warum ein Datenbankexport?

Ein Debian-Wechsel aktualisiert auch glibc und ICU. Dadurch können sich die
Sortierregeln von Texten ändern; vorhandene PostgreSQL-Indizes können dann falsch
sortiert sein. Nur `REFRESH COLLATION VERSION` auszuführen repariert keine Indizes.
[PostgreSQL erläutert die Abhängigkeit von Betriebssystembibliotheken](https://www.postgresql.org/docs/17/sql-altercollation.html).

Die folgende Vorgehensweise importiert einen logischen Dump in eine frisch
initialisierte PostgreSQL-17-Datenbank auf Trixie. Dabei entstehen alle Indizes
mit den neuen Bibliotheken. Das bisherige Volume bleibt erhalten. Den Ablauf
zuerst isoliert mit einer Sicherung testen; ein Wartungsfenster und Platz für
Dump sowie beide Datenbank-Volumes einplanen.

Die Befehle gelten für die mitgelieferte Compose-Konfiguration mit Datenbank und
Benutzer `noscribe`. Eigene Benutzer, externe Datenbanken, Erweiterungen oder
zusätzliche Rollen benötigen einen entsprechend angepassten Sicherungsplan.

## 1. Schreibzugriffe stoppen und sichern

Neue Uploads pausieren, laufende Aufträge und Zustellungen auslaufen lassen.
Noch mit der bisherigen Bookworm-Konfiguration:

```sh
docker compose stop caddy web mcp worker importer notifier
mkdir -p backups
chmod 700 backups
umask 077
docker compose exec -T db pg_dump -U noscribe -d noscribe -Fc > backups/pre-trixie.dump
docker compose exec -T db pg_restore --list < backups/pre-trixie.dump > backups/pre-trixie.contents
```

Nur nach erfolgreichem Dump fortfahren. Auch `.env`, insbesondere `M365_TOKEN_KEY`,
den tatsächlichen `DATA_PATH`, Logos, Zertifikate und den bisherigen Quellstand
sichern; siehe [konsistentes Backup](operations.md#konsistentes-backup).
Während des gesamten Wechsels keine schreibenden Dienste wieder starten.

## 2. Neues Volume konfigurieren und Images bauen

Den geprüften Trixie-Quellstand auschecken. Die vorhandene `.env`, Datenordner und
Projektbezeichnung beibehalten. Folgenden Abschnitt in `compose.override.yaml`
anlegen oder in eine vorhandene Datei integrieren; andere Overrides erhalten:

```yaml
services:
  db:
    volumes:
      - postgres-trixie-data:/var/lib/postgresql/data

volumes:
  postgres-trixie-data:
```

Compose berücksichtigt diese Datei automatisch und ersetzt die Volume-Zuordnung
am gleichen Containerpfad. Bei eigener Verwendung von `-f` oder `COMPOSE_FILE`
muss die Datei ausdrücklich Bestandteil dieser Dateiliste sein.
[Compose-Regeln für Overrides](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/).

Das neue Volume muss leer und unbenutzt sein. Den Inhalt einer vorhandenen
Datenbank niemals durch einen weiteren Import vermischen. Das alte
`postgres-data`-Volume weder löschen noch an den neuen Trixie-Container hängen.

```sh
docker compose config --quiet
docker compose pull db
docker compose build --pull
docker compose up -d --no-deps --wait db
```

Alle Befehle müssen erfolgreich sein, bevor der nächste ausgeführt wird.
Nach dem Start sollte `docker compose exec db cat /etc/os-release` Debian 13
anzeigen. Noch keine Anwendung starten.

## 3. Wiederherstellen und prüfen

```sh
docker compose exec -T db pg_restore -U noscribe -d noscribe --no-owner --exit-on-error < backups/pre-trixie.dump
docker compose exec -T db vacuumdb -U noscribe -d noscribe --analyze-in-stages
docker compose exec -T db psql -X -U noscribe -d noscribe -v ON_ERROR_STOP=1 -c \
  "SELECT datname, datcollversion, pg_database_collation_actual_version(oid) AS actual_version FROM pg_database WHERE datname = current_database();"
```

Gespeicherte und tatsächliche Sortierversion müssen übereinstimmen; bei
versionlosen Sortierregeln können beide leer sein. Tabellen, Auftragsanzahl,
Benutzerzuordnungen und Stichproben der Transkripte mit der Sicherung vergleichen.
Erst nach erfolgreichem Import und Prüfung:

```sh
./start.sh
docker compose ps
```

Anmeldung, Upload, Transkription, Download und die verwendeten Integrationen testen.
`compose.override.yaml` dauerhaft beibehalten und mit der Betreiberkonfiguration
sichern. Sie wird nicht ins Repository oder in den Docker-Build aufgenommen.
Alle folgenden Starts und Backups müssen dieselbe Compose-Konfiguration verwenden.

## Rückkehr zum bisherigen Stand

Solange auf Trixie noch keine neuen Daten geschrieben wurden, können nach Stoppen
aller Dienste der alte Quellstand, die alte Volume-Zuordnung und die alten Images
wieder verwendet werden. Sobald neue Aufträge oder Konfigurationsänderungen erfolgt
sind, ist das alte Volume veraltet: Dann ist eine abgestimmte Wiederherstellung
aus einer aktuellen Sicherung erforderlich. Ein blosser Wechsel der Volume-Zuordnung
würde diese Änderungen verlieren. `docker compose down -v` gehört nicht zu diesem Ablauf.
