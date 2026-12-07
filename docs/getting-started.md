<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Getting Started

Ziel: eine eigene kurze Aufnahme hochladen und das erste Transkript herunterladen.
Diese Anleitung beginnt mit einer lokalen Installation auf dem Docker-Rechner.
Für den Betrieb auf einem Server gelten zusätzlich die
[DNS-/HTTPS-Schritte](installation.md#andere-domain-oder-ports).

## 1. Voraussetzungen prüfen

Docker mit Compose v2 oder neuer, Python 3, OpenSSL und Internetzugang müssen
vorhanden sein. Plane mindestens 8 GB Docker-RAM und mehrere GB freien Speicher
ein; die Referenzinstallation nutzt 4 CPUs und 16 GiB RAM. Für den M365-Modus benötigst du einen
Microsoft-Entra-Mandanten und die Berechtigung, eine eigene App samt Rollen
und Benutzerzuweisungen einzurichten. Es gibt keinen anonymen Benutzerzugang.

```sh
docker version
docker compose version
python3 --version
openssl version
```

## 2. Audio-zu-Text starten

```sh
git clone --branch v0.4.0 https://github.com/dini-IT/audio-zu-text.git
cd audio-zu-text
./start.sh
```

`start.sh` erzeugt zufällige Geheimnisse in `.env`, ein lokales TLS-Zertifikat und
die Datenverzeichnisse. Es baut die Images und startet die Dienste. Beim ersten
Mal werden Software und Sprachmodelle heruntergeladen; der Worker kann länger
mit der Vorbereitung beschäftigt sein. Die Anwendung wird anfangs nur an
`127.0.0.1` gebunden.

Erfolgskontrolle:

```sh
docker compose ps
docker compose logs --tail=100 worker
```

Einmalige Migrationsdienste dürfen mit Status `Exited (0)` enden. Die dauerhaften
Dienste sollen laufen und gesund sein. Ein laufender Worker kann seine Modelle
noch vorbereiten; vor der Probetranskription auf die Bereitschaftsanzeige warten.

## 3. Die lokale HTTPS-Adresse erreichbar machen

`audio.test` auf dem verwendeten Rechner auf `127.0.0.1` auflösen, beispielsweise
über diesen Eintrag in dessen Hosts-Datei:

```text
127.0.0.1 audio.test
```

Dem konkret erzeugten Zertifikat `tls/audio.test.crt` im Betriebssystem bzw.
Browser vertrauen. Die [Installationsanleitung](installation.md#lokaler-einstieg)
beschreibt das Vorgehen. Danach `https://audio.test` öffnen: Die Anmeldeseite mit
dem Hinweis zur Betreiber-Einrichtung sollte ohne Zertifikatswarnung erscheinen.
Keine TLS-Prüfung abschalten.

Wenn Browser und Docker auf verschiedenen Rechnern laufen, ist `127.0.0.1` nicht
die Serveradresse. Dann zuerst [Serverdomain, DNS und HTTPS](installation.md)
einrichten; alle folgenden Callback-Adressen müssen diese tatsächliche Domain verwenden.

## Lokalen Admin einrichten

Diese Option gehört zum Entwicklungsstand für v0.5.0. Im Checkout des
Feature-Branches auf einer frischen Installation `AUTH_MODE=local ./start.sh`
ausführen. Für einen Parallelbetrieb eigene Ports, Datenverzeichnisse,
Compose-Projektnamen und Schlüssel verwenden.

1. Die HTTPS-Adresse der Installation öffnen. Mit `admin` oder dem konfigurierten
   `LOCAL_ADMIN_USERNAME` und dem Inhalt von `private/bootstrap/admin-initial-password`
   anmelden. Die Secret-Datei sollte nur für den Betreiber lesbar sein.
2. Ein eigenes Passwort mit 15 bis 128 Zeichen setzen und bestätigen.
3. Den QR-Code mit der Authenticator-App scannen oder den Einrichtungsschlüssel als
   zeitbasierten Eintrag manuell eingeben. Den sechsstelligen Code auf der Website bestätigen.
4. Die acht Wiederherstellungscodes im Passwortmanager sichern und die Sicherung
   bestätigen. Unter **Administration** lassen sich jetzt weitere Konten anlegen.
   Bei der nächsten Admin-Anmeldung werden das eigene Passwort und TOTP verlangt.

Nach dem Passwortwechsel wird die Initialdatei nicht mehr benötigt. Ein Neustart
übernimmt das bestehende Konto. Falls das Initialpasswort vorher abläuft, als
Betreiber eine neue Datei mit eigenem, zufälligem Passwort bereitstellen und
`docker compose run --rm --no-deps migrate python -m app.manage reissue-local-admin`
ausführen. Passwörter und Authenticator-Schlüssel gehören nicht in Tickets oder Logs.
`.env` mit dem Installationsschlüssel separat und geschützt zusammen mit dem
Datenbank-Backup aufbewahren. Für den ersten Upload weiter bei Abschnitt 5.

## 4. Microsoft-Anmeldung einrichten

In Entra eine **Single-Tenant-App** namens **Audio-zu-Text** registrieren:

1. Web-Callback `https://audio.test/auth/callback` anlegen.
2. App-Rollen für Benutzer/Gruppen mit den Werten `Audio.Admin` und `Audio.User` anlegen.
3. Bei der Unternehmensanwendung Benutzerzuweisung verlangen und dem eigenen
   Betreiberkonto `Audio.Admin` zuweisen. Weitere Benutzer erhalten `Audio.User`.
4. Einen geheimen Clientschlüssel erstellen und dessen **Wert** sicher erfassen.
5. Auf dem Docker-Rechner ausführen:

   ```sh
   docker compose exec web python -m app.manage configure-entra
   docker compose exec web python -m app.manage status
   ```

Der erste Befehl fragt Mandanten-ID, App-ID und den Schlüsselwert ab; die
Schlüsseleingabe erfolgt verdeckt. `status` zeigt den Einrichtungsstand ohne
Geheimnisse. Das erste angemeldete Konto wird nicht automatisch Administrator.

Für die vollständigen Portal-Schritte und optionalen OneDrive-/SharePoint-Zugriff
siehe [Entra und Microsoft 365](entra.md). Für einen lokalen Upload sind keine
Graph-Dateiberechtigungen nötig. MFA und Conditional Access bleiben Sache des Mandanten.

## 5. Die erste Aufnahme transkribieren

1. `https://audio.test` öffnen und **Mit Microsoft anmelden** wählen.
2. Eine eigene kurze Aufnahme hochladen, zum Beispiel 20 bis 60 Sekunden Sprache.
3. Sprache wählen und für den ersten Test die Sprechererkennung ausschalten.
4. Den Auftrag öffnen: Das **Live-Transkript** wächst mit jedem erkannten Abschnitt.
   Der Balken zeigt den geschätzten Gesamtfortschritt, einschliesslich Vorbereitung
   und Sprechererkennung. Auf **Fertig** warten und TXT oder HTML herunterladen.
5. Den Text mit der Aufnahme vergleichen. Dialekte und Namen können Fehler enthalten.

Standard ist `large-v3-turbo`. Für einen schnelleren Test `NOSCRIBE_MODEL=small`
in `.env` setzen und `docker compose up -d` ausführen; das gilt für neue Aufträge.
Bereits angelegte Aufträge behalten ihr Modell. MCP erlaubt die Modellwahl pro Auftrag.

Die Live-Ansicht aktualisiert sich ungefähr jede Sekunde. noScribe liefert Wörter
in erkannten Abschnitten; während ein Abschnitt berechnet wird, kann die Anzeige
kurz stehen bleiben. 100 % werden erst nach erfolgreichem Speichern gemeldet.
Du kannst die Seite schliessen und später wieder öffnen. **Automatisch folgen**
führt zum neuesten Text; beim Zurückscrollen pausiert das Nachführen.
Bei langen Aufnahmen zeigt die Vorschau die letzten 50 000 Zeichen. Das fertige
Transkript enthält weiterhin den vollständigen Text. Ein fehlgeschlagener Versuch
wird nicht als fertiges Transkript veröffentlicht; ein erneuter Versuch startet
mit einer leeren Vorschau.

Unter **Meine Aufnahmen** siehst du zuerst die zehn neuesten Aufnahmen.
Für ältere Aufnahmen wählst du im Feld **Seite** die gewünschte Seite.
Über **Aufnahmen pro Seite** kannst du auch 25, 50 oder 100 Einträge anzeigen.

### Eine Predigt per YouTube-Link transkribieren

In der Transkriptionsansicht oben den Reiter **YouTube** wählen und den Link zu einem einzelnen
Video oder Livestream einfügen. Sprache und Sprechererkennung wählen und
**Transkribieren** anklicken. Videos und archivierte Livestreams werden in voller
Länge übernommen, auch bei einem Link mit Zeitmarke.

Bei einer laufenden Übertragung stehen zwei Möglichkeiten zur Wahl:

- **Nach Streamende transkribieren** zeichnet bis zum Ende auf und erstellt dann das Transkript.
- **Während des Streams mitlesen** zeigt während der Aufnahme vorläufigen Text in Abschnitten von etwa 20 Sekunden, zuzüglich Rechenzeit. Nach dem Ende erstellt noScribe das vollständige Transkript der Aufnahme mit den gewählten Sprecheroptionen.

Die Live-Aufnahme beginnt, wenn ein Worker den Auftrag übernimmt. Wer auch den
Anfang eines bereits laufenden Gottesdienstes braucht, kann nach seiner
Veröffentlichung den Mitschnitt als Video einreichen. Einen geplanten Stream
erst nach Sendebeginn einreichen. Das Schliessen des Browsers unterbricht die
Aufnahme nicht. Ein Abbruch während der Aufnahme verwirft die unvollständige Tonspur.

Der Worker braucht Internetzugriff auf YouTube und dessen Medienserver. Der Link
muss dort ohne Anmeldung abspielbar sein. Die gespeicherte WAV-Tonspur benötigt
rund 110 MiB pro Stunde. Beim voreingestellten Limit von 500 MiB passen rund
4 Stunden und 33 Minuten in eine Aufnahme. Für längere Gottesdienste
`MAX_UPLOAD_MB` und `JOB_TIMEOUT_SECONDS` passend setzen. Auch für YouTube gilt
die Obergrenze von 24 Stunden. Der Worker lädt die Medien per HTTPS von YouTubes
Medienservern. Der XML- und netzwerkfreie Decoder erhält nur die Mediendaten
über eine Pipe. noScribe erhält die daraus erzeugten PCM-Samples.

## 6. Die Installation anpassen

Im [README](../README.md#konfiguration) stehen sämtliche Betreiberoptionen,
einschliesslich eigenem Namen, Logo und Farben. Ohne Vorgaben erscheint die
neutrale Anwendung ohne Firmenlogo. Ein eigenes Logo wird schreibgeschützt
zur Laufzeit eingebunden und benötigt keinen neuen Image-Build.

Optional danach einrichten:

- [REST-API](api.md) mit persönlichem Token
- [MCP](mcp.md) für authentifizierte KI-Clients
- [Microsoft 365](entra.md) für OneDrive-/SharePoint-Dateien
- [Betrieb](operations.md) mit Sicherung, Wiederherstellung und Überwachung

Vor einem breiteren Einsatz eine Sicherung samt Wiederherstellung prüfen.
`.env`, insbesondere `M365_TOKEN_KEY`, sicher zusammen mit den verschlüsselten Daten aufbewahren.

## Wenn etwas nicht funktioniert

| Beobachtung | Nächster Schritt |
|---|---|
| Browser findet `audio.test` nicht | Namensauflösung auf dem Browser-Rechner prüfen |
| Zertifikatswarnung | Domain und konkretes Zertifikat prüfen; korrektes Zertifikatsvertrauen herstellen |
| Microsoft meldet eine falsche Umleitungsadresse | URI einschliesslich Schema, Port und `/auth/callback` mit `/auth/setup` abgleichen |
| Anmeldung wird trotz erfolgreichem Microsoft-Login abgelehnt | Mandant, Benutzerzuweisung und exakten Rollenwert `Audio.User`/`Audio.Admin` prüfen |
| Auftrag bleibt in der Warteschlange | `docker compose ps` und Worker-Protokoll prüfen; der erste Modell-Download kann dauern |
| Webdienst startet nach Branding-Änderung nicht | Logo-Datei, Leserechte, Dateityp/Grösse und sechsstellige Hex-Farben prüfen |
| `.env`-Änderung wird nicht übernommen | `docker compose up -d` ausführen; `restart` allein reicht nicht |

Nur Protokolle ohne Tokens, Schlüssel, Aufnahmen oder Transkriptinhalte weitergeben.
Die [Release-Notizen](release-0.4.0.md) beschreiben die Änderungen und das Upgrade.
