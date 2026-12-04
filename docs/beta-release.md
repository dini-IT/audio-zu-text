<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.1.0-beta.2

Zweite Quellcode-Beta für selbst gehostete Audiotranskription mit noScribe und
Microsoft Entra ID. Diese Version ergänzt die Live-Ansicht, ordnet die Navigation
und aktualisiert die Containerbasis. Sie richtet sich weiterhin an begleitete
Testinstallationen; es ist noch kein stabiler Release mit langfristigem Support.

## Neu seit Beta 1

- Aufgeräumte Seitenleiste: **Neue Transkription** als Hauptaktion, gruppierte
  Einstellungen und aktive Bereichsmarkierung, auch auf Transkriptseiten.
- **Live-Transkript** mit optionalem automatischem Nachführen. Die Ansicht fragt
  jede Sekunde nach neuen Ergebnissen; noScribe liefert erkannte Textabschnitte.
  Ein Neuladen erhält den aktuellen Text und Fortschritt.
- **Fortschrittsbalken mit Prozentanzeige**, einschliesslich Vorbereitung und
  Sprechererkennung. Die Anzeige ist eine Schätzung wie in noScribe; 100 % werden
  erst nach erfolgreichem Speichern erreicht.
- Python **3.14.10** und **Debian 13 (Trixie)** für die Anwendungscontainer;
  PostgreSQL bleibt auf Hauptversion 17 und verwendet ebenfalls Trixie.
  Caddy bleibt Alpine-basiert.
- Erweiterte Laufzeitprüfung für WAV-/MP3-Decoding und dokumentierter Upgradeweg
  für bestehende Bookworm-Datenbanken.

Anmeldung, Besitzertrennung, Modelle, TXT-/HTML-Export, REST-API, Webhooks und MCP
bleiben erhalten. `large-v3-turbo` ist Standard, `small` die schnelle MCP-Option.
Name, Farben und Logo bleiben konfigurierbar; ohne Vorgabe erscheint kein Betreiberlogo.

## Neue Installation

Voraussetzungen: Docker mit Linux-Containern und Compose, Python 3, OpenSSL,
mindestens 8 GB Docker-RAM, mehrere GB freier Speicher, eigene Entra-App und HTTPS.
Der mitgelieferte Worker rechnet auf der CPU.

```sh
git clone --branch v0.1.0-beta.2 https://github.com/dini-IT/audio-zu-text.git
cd audio-zu-text
./start.sh
```

Danach Namensauflösung, Zertifikatsvertrauen und Microsoft-Anmeldung gemäss
[Getting Started](getting-started.md) einrichten. Die vollständige
[Installation](installation.md) und die [Konfiguration im README](../README.md#konfiguration)
beschreiben eigene Domains, Betreiberoptionen und Branding.

## Aktualisierung

Vor dem Update Datenbank, Aufnahmen, `.env`, Zertifikate und Logos sichern;
laufende Aufträge zuerst abschliessen lassen. Die bisherige Konfiguration und
`APP_DOMAIN` erhalten. Bestehende Installationen aktualisieren sich nicht automatisch.

**Von Beta 1 / Bookworm:** Zuerst die [Trixie-Upgrade-Anleitung](upgrading-trixie.md)
befolgen. Der Wechsel der Betriebssystembibliotheken kann die PostgreSQL-Sortierung
ändern. Die Anleitung nutzt einen logischen Export und ein neues Datenbank-Volume;
das bisherige Volume bleibt erhalten. Das Update ist kein PostgreSQL-Hauptversionswechsel.

**Bereits auf dem geprüften Trixie-Stand:** Nach der Sicherung den Tag
`v0.1.0-beta.2` auschecken und `./start.sh` ausführen. Web und Worker müssen aus
demselben Quellstand neu gebaut werden. Diese Beta ergänzt keine Datenbankmigration,
keine neue Betreiberoption und keine zusätzlichen Entra-Berechtigungen.

Der veröffentlichte Tag `v0.1.0-beta.1` bleibt unverändert.

## Prüfung

- 256 automatisierte Tests auf isoliertem PostgreSQL, unter anderem für
  Besitzerzugriff, veraltete Verarbeitungsversuche, begrenzte Vorschauen und
  sichere Textdarstellung.
- Lokale echte Transkription mit Python 3.14.10/Trixie auf ARM64, mit und ohne
  Sprechererkennung; Desktop-/Mobilansicht, Neuladen und TXT-Download geprüft.
- GitHub CI prüft zusätzlich den Linux-x86-64-CPU-Worker, native Bibliotheken,
  Lizenzen, Python-Abhängigkeiten und die vollständige Historie auf Secret-Muster.
- Das Validierungsarchiv enthält die tatsächlich installierten Abhängigkeiten,
  Auditberichte und den FFmpeg-Buildstand des Release-Kandidaten.

Die [Testdokumentation](installation-test.md) trennt die ursprüngliche VM-Prüfung
von den späteren lokalen Prüfungen. Noch nicht vollständig Ende zu Ende geprüft:
normaler Benutzer gegenüber nicht zugewiesenem Konto, OneDrive/SharePoint,
Webhook-Zustellung und vollständige KI-Client-OAuth-Verbindung im Referenzmandanten.
Last-/Langzeitbetrieb, Zertifikatserneuerung und Offsite-Backups bleiben Betreiberaufgaben.

## Bekannte Grenzen

- Die Live-Vorschau zeigt bei langen Aufnahmen die letzten 50 000 Zeichen;
  das fertige Transkript bleibt vollständig. Ein neuer Versuch startet leer.
- Fortschritt und Text können während der Berechnung eines Abschnitts stehen bleiben.
  Vorläufige Texte werden bei einem Fehler nicht als fertige Downloads veröffentlicht.
- Keine Bearbeitung von Transkripten und keine automatische Ordnerüberwachung.
- Dialekte, Namen und wichtige Aussagen anhand der Originalaufnahme prüfen.
- Jeder MCP-Benutzer muss sich zunächst in der Weboberfläche anmelden. Ein KI-Client
  erhält die von ihm abgerufenen Transkripttexte; native Dateianhänge sind clientabhängig.
- Die [Sicherheitsbewertung](security-review.md) dokumentiert weiterhin drei
  Inferenz-CVEs und zwei unter Linux nicht anwendbare Build-Meldungen mit befristeten,
  paketgebundenen Ausnahmen. Nur vertrauenswürdige Modell-Checkpoints verwenden.
- Docker Compose startet einen lediglich als `unhealthy` markierten Container nicht
  automatisch neu; Neustartregeln greifen bei beendeten Prozessen.

## Lieferung und Lizenz

Eigener Projektinhalt: **AGPL-3.0-only**. Drittsoftware und Modelle behalten ihre
[Lizenzen und Namensnennungen](../THIRD_PARTY_NOTICES.md).

Dieser Release enthält ein Quellenarchiv, ein Validierungsarchiv und `SHA256SUMS`.
Keine fertigen Container-Images, Modellgewichte, Aufnahmen oder Zugangsdaten sind
beigefügt. Der Link **Quellcode · AGPL-3.0** in der Anwendung liefert den tatsächlichen
Build-Quellcode. Abhängigkeitsinventare gelten für den geprüften Build; künftig
aufgelöste Unterabhängigkeiten können abweichen.

Fehler mit synthetischen Daten über die [Issue-Vorlagen](https://github.com/dini-IT/audio-zu-text/issues/new/choose)
melden. Sicherheitsprobleme vertraulich gemäss [SECURITY.md](../SECURITY.md).
