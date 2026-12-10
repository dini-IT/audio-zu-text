<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Getting Started

Für die Installation auf dem eigenen Rechner oder einem Server im LAN mit dem [Homelab-Startassistenten](homelab.md) beginnen. Er zeigt für beide Wege die Adresse, das Zertifikat und den nächsten Anmeldeschritt.

## Lokalen Admin einrichten

Bei einer Neuinstallation im Startdialog `local` wählen oder das Startskript
direkt mit `AUTH_MODE=local ./start.sh` aufrufen. Für einen Parallelbetrieb eigene Ports, Datenverzeichnisse,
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
Datenbank-Backup aufbewahren. Weiter mit [der ersten Aufnahme](#die-erste-aufnahme-transkribieren).

## Microsoft-Anmeldung einrichten

In Entra eine **Single-Tenant-App** namens **Audio-zu-Text** registrieren:

1. Den vom Assistenten ausgegebenen Web-Callback anlegen, zum Beispiel `https://localhost:8443/auth/callback`.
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

## Die erste Aufnahme transkribieren

1. Die beim Start ausgegebene Adresse öffnen und mit der gewählten Anmeldeart anmelden.
2. **Audiodatei auswählen** anklicken und eine eigene kurze Aufnahme wählen. Zum Ausprobieren kannst du auch unter **Beispiel öffnen → Beispieldatei laden** das mitgelieferte Hörbeispiel herunterladen und anschliessend auswählen.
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
| Browser findet den LAN-Server nicht | Prüfen, ob der gewählte DNS-Name auf dem Browsergerät zur LAN-IP des Servers auflöst |
| Zertifikatswarnung | Domain und konkretes Zertifikat prüfen; korrektes Zertifikatsvertrauen herstellen |
| Microsoft meldet eine falsche Umleitungsadresse | URI einschliesslich Schema, Port und `/auth/callback` mit `/auth/setup` abgleichen |
| Anmeldung wird trotz erfolgreichem Microsoft-Login abgelehnt | Mandant, Benutzerzuweisung und exakten Rollenwert `Audio.User`/`Audio.Admin` prüfen |
| Auftrag bleibt in der Warteschlange | `docker compose ps` und Worker-Protokoll prüfen; der erste Modell-Download kann dauern |
| Webdienst startet nach Branding-Änderung nicht | Logo-Datei, Leserechte, Dateityp/Grösse und sechsstellige Hex-Farben prüfen |
| `.env`-Änderung wird nicht übernommen | `docker compose up -d` ausführen; `restart` allein reicht nicht |

Nur Protokolle ohne Tokens, Schlüssel, Aufnahmen oder Transkriptinhalte weitergeben.
Die [Release-Notizen](release-0.6.0.md) beschreiben die Änderungen und das Upgrade.
