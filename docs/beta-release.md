<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Audio-zu-Text 0.1.0-beta.1

Erste Beta für selbst gehostete Audiotranskription mit noScribe und Microsoft Entra ID.
Sie richtet sich an Betreiber, die eine begleitete Testinstallation einrichten und
Rückmeldungen geben möchten. Noch kein stabiler Release mit langfristigem Support.

## Enthalten

- Web-Upload, persönliche Auftragslisten, Sprachwahl und optionale Sprechererkennung.
- Neutraler Auftritt ohne Betreiberlogo; Name, Untertitel, Logo und Farben konfigurierbar.
- [Getting Started](getting-started.md) und [Konfiguration im README](../README.md#konfiguration).
- TXT-/HTML-Export und Download der Originalaufnahme.
- Anmeldung über den eigenen Entra-Mandanten mit `Audio.User` und `Audio.Admin`.
- REST-API, persönliche API-Tokens und signierte Webhooks.
- MCP über Streamable HTTP und persönliche OAuth-Anmeldung; `large-v3-turbo`
  als Standard, `small` als schnelle Option. Die Weboberfläche verwendet das
  konfigurierte Standardmodell.
- Optionale OneDrive-/SharePoint-Anbindung mit separater Berechtigungsfreigabe.
- Im Docker-Build enthaltenes Quellcodearchiv, erreichbar über den sichtbaren
  Link «Quellcode · AGPL-3.0» – unabhängig vom Zugang zu GitHub.

## Installation und Aktualisierung

Voraussetzungen: Linux-Docker-Host mit Compose, mindestens 8 GB RAM als Ausgangspunkt,
mehrere GB freier Speicher, eigene Entra-App und korrekt eingerichtetes HTTPS.
Geprüfte Referenzinstallation: Debian 13, x86-64, 4 CPUs und 16 GiB RAM.
Der mitgelieferte Worker rechnet auf der CPU.

Nach Veröffentlichung des Tags:

```sh
git clone --branch v0.1.0-beta.1 https://github.com/dini-IT/audio-zu-text.git
cd audio-zu-text
./start.sh
```

Die vollständige [Installation](installation.md) beschreibt DNS, Zertifikate und
Entra. Vor Updates Datenbank, Aufnahmen und Konfiguration sichern.
Bestehende Installationen müssen ihre Domain in `APP_DOMAIN` ausdrücklich setzen.
Web und Worker aus demselben Stand neu bauen. Die beiden Standardmodelle werden
auf geprüfte Revisionen fixiert; ältere Modell-Caches werden einmal abgeglichen
und um Lizenzhinweise ergänzt. Dafür muss der Modell-Download erreichbar sein.

## Prüfung und Grenzen

Die [frische Installation](installation-test.md) wurde mit echter Anmeldung,
Transkription eines öffentlichen Demoausschnitts, Downloads, Backup/Restore und
Neustart geprüft. Der Beta-Kandidat ergänzt Tests für den Quellcode-Download,
den Ausschluss von Betriebsdaten und die fixierten Modellstände. GitHub CI prüft
Integrationstests, den echten CPU-Worker-Build und die vollständige Historie auf
bekannte Secret-Muster. Abhängigkeitsinventare werden als CI-Artefakte aufbewahrt.

Noch nicht als vollständiger Ende-zu-Ende-Test in der Referenzinstallation
validiert: normaler Benutzer gegenüber nicht zugewiesenem Konto, OneDrive/
SharePoint, Webhook-Zustellung und die vollständige Claude-OAuth-Verbindung.
Automatisierte Tests decken die zugehörigen Rollen- und Besitzerprüfungen ab.
Last-/Langzeitbetrieb, Zertifikatserneuerung und regelmässige Offsite-Sicherungen
sind zusätzlich durch den jeweiligen Betreiber zu prüfen und einzurichten.

Die [Sicherheitsprüfung](security-review.md) nennt behobene Pakete und drei
befristet dokumentierte CVE-Ausnahmen im festgelegten Inferenz-Worker sowie zwei
unter Linux nicht anwendbare Build-Meldungen. Der
Worker darf ausschliesslich vertrauenswürdige Modell-Checkpoints laden.

Weitere Grenzen:

- Keine Bearbeitung von Transkripten und keine automatische Ordnerüberwachung.
- Dialekte, Namen und wichtige Aussagen anhand der Originalaufnahme prüfen.
- Jeder MCP-Benutzer muss sich einmal in der Weboberfläche anmelden.
- Ein KI-Client erhält die Transkripttexte, die über den Konnektor abgerufen werden.
- Docker Compose startet einen nur als `unhealthy` markierten Container nicht von
  selbst neu. Neustartregeln greifen bei beendeten Prozessen; Überwachung bleibt nötig.
- Native Datei-Anhänge werden nicht von jedem MCP-Client automatisch übertragen.
  Der Web-Upload mit anschliessender MCP-Abfrage ist der gemeinsame Weg.

## Lizenz, Lieferung und Rückmeldungen

Eigener Projektinhalt: **AGPL-3.0-only**. Drittsoftware und Modelle behalten ihre
[Lizenzen und Namensnennungen](../THIRD_PARTY_NOTICES.md).
Dieser Release enthält Quellcode, keine fertigen Container-Images, Modellgewichte,
Zugangsdaten oder Demoaufnahmen. Die Abhängigkeitsinventare beziehen sich auf den
geprüften Build, nicht auf sämtliche zukünftig aufgelösten Unterabhängigkeiten.

Fehler mit synthetischen Daten über die [Issue-Vorlagen](https://github.com/dini-IT/audio-zu-text/issues/new/choose)
melden. Sicherheitsprobleme vertraulich gemäss [SECURITY.md](../SECURITY.md).
