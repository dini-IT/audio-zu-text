<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Änderungsprotokoll

## 0.9.0 – 14. Dezember 2026

- Unter **Einstellungen → Darstellung** lässt sich pro Benutzerkonto **Hell**, **Dunkel** oder **System** auswählen. Standardmässig folgt die Weboberfläche dem Farbschema des Geräts.
- Der Worker aktualisiert PyTorch, TorchAudio, beide Lightning-Pakete und setuptools. Vor der Sprechererkennung prüft er die mitgelieferten Modelle und beschränkt das Laden auf die benötigten Datentypen. Die CI prüft alle Pakete ohne die bisherigen Ausnahmen und transkribiert das Hörbeispiel auf AMD64 und ARM64. [Release-Notizen, Docker-Images und Upgrade](docs/release-0.9.0.md)

## 0.8.1

- Der Homelab-Assistent zeigt die Browseradresse erst an, wenn die Anmeldeseite über HTTPS erreichbar ist. Bei einem Timeout nennt er den letzten Fehler. [Release-Notizen, Docker-Images und Upgrade](docs/release-0.8.1.md)

## 0.8.0

- Direktstart mit Hörbeispiel, durchsuchbare Transkriptansicht mit Audio-Zeitmarken und Homelab-Startassistent mit vorgebauten Docker-Images. [Release-Notizen und Upgrade](docs/release-0.8.0.md)

## 0.6.0 – 7. Dezember 2026

- Administratoren können die Konten der Installation nach Namen oder Benutzernamen suchen. Die Übersicht zeigt 25 Konten pro Seite, ihre Rolle, den Zugriffsstatus und die letzte Webanmeldung. [Release-Notizen und Upgrade](docs/release-0.6.0.md)

## 0.5.0 – 7. Dezember 2026

- Neue Installationen können lokale Konten mit Passwort und Authenticator verwenden.
  Der erste lokale Admin richtet MFA per QR-Code oder Einrichtungsschlüssel ein.
  Bestehende M365-Konten behalten beim Upgrade ihre Aufnahmen, gültigen Sitzungen
  und persönlichen Tokens. [Release-Notizen und Upgrade](docs/release-0.5.0.md)

## 0.4.0 – 7. Dezember 2026

- Über `POST /api/v1/jobs/youtube` lassen sich Videos und Livestreams mit einem persönlichen API-Token zur Transkription einreichen. Mit demselben Idempotenzschlüssel und denselben Optionen liefert das MCP-Werkzeug `transcribe_youtube` denselben Auftrag. [Release-Notizen und Upgrade](docs/release-0.4.0.md)

## 0.3.0 – 7. Dezember 2026

- «Meine Aufnahmen» zeigt standardmässig die zehn neuesten Aufnahmen. Pro Seite sind auch 25, 50 oder 100 Einträge wählbar.
- Über «Seite» direkt zu älteren Aufnahmen springen. Die automatische Aktualisierung behält die aktuelle Seite bei. [Release-Notizen und Upgrade](docs/release-0.3.0.md)

## 0.2.1 – 7. Dezember 2026

- «Aus Microsoft 365» in der Hauptnavigation und neben «Neue Transkription» ausgeblendet. [Release-Notizen und Upgrade](docs/release-0.2.1.md)

## 0.2.0 – 6. Dezember 2026

- Videos und archivierte Livestreams über einen YouTube-Link in der Weboberfläche oder über MCP transkribieren.
- Bei laufenden Streams zwischen Aufzeichnung mit anschliessender Transkription und einer Live-Vorschau wählen.
- YouTube-Medien, einschliesslich HLS-Segmenten, durchlaufen den eingeschränkten Medienleser aus v0.1.1.
- Der Worker erkennt das natürliche Ende eines Livestreams auch anhand des letzten bestätigten Segments im YouTube-Audioarchiv. [Release-Notizen und Upgrade](docs/release-0.2.0.md)

## 0.1.1 – 6. Dezember 2026

- Der Worker installiert `filelock` 4.3.3. Weitere Updates betreffen Flask-WTF
  (1.3.0), psycopg (3.3.9) und die noScribe-Abhängigkeit CustomTkinter (6.0.0).
- Fremde Medien werden mit einem XML- und netzwerkfreien Leser geprüft. noScribe
  erhält frisch erzeugte PCM-Audiodaten. ONNX-Telemetrie ist im Worker deaktiviert.
- Die Images verlangen korrigierte Trixie-Pakete für OpenSSL und libzstd1.
- GitHub Actions lädt die CI-Prüfberichte mit `actions/upload-artifact` 7.0.2 hoch.
- Das Upgrade verwendet das bestehende Datenbankschema `006`.
  [Release-Notizen, Upgrade und bekannte Sicherheitsbefunde](docs/release-0.1.1.md)

## 0.1.0 – 5. Dezember 2026

Erster stabiler Quellcode-Release mit dem Funktionsstand von Beta 3 und
Datenbankschema `006`. Auf zwei Linux-Installationen wurden die
Wiederherstellung und die Transkription über die Weboberfläche geprüft.
Ein zusätzlicher MCP-Auftrag lieferte für dieselbe Aufnahme denselben Wortlaut
und Zeitstempel wie der Webtest. [Release-Notizen und Upgrade](docs/release-0.1.0.md)

## 0.1.0-beta.3 – 4. Dezember 2026

- Transkriptionsengine von noScribe 0.7.2 auf den offiziellen Release 0.8 aktualisiert.
- Persönliche Aufbewahrungsfrist und zentrale Administrator-Höchstfrist unter
  Einstellungen → Aufbewahrung. Standardmässig ausgeschaltet; bei zwei gesetzten
  Fristen gilt die kürzere. Beendete Aufnahmen samt Transkripten und Arbeitsdateien
  werden nach Fristablauf über den vorhandenen Importer entfernt.
- Wartende und laufende Aufträge in Weboberfläche, REST und MCP abbrechen.
  Der Status bestätigt den Abbruch erst nach dem Beenden der Verarbeitung;
  Originalaufnahmen bleiben für einen neuen Versuch erhalten.
- Schema-Migration `006` für die optionalen Fristen und Abbruchstatus.
  Beim Update aktive Aufträge auslaufen lassen und alle Anwendungsdienste aus
  demselben Quellstand neu bauen und starten.
- Warteschlangenposition und grobe Wartezeit bis zum Start in Auftragsliste,
  Detailansicht sowie REST- und MCP-Status. Schätzungen berücksichtigen verfügbare
  Worker, Audiodauer, Modell und Sprechererkennung. Bei fehlender Datengrundlage
  oder unterbrochener Verarbeitung wird keine Wartezeit erfunden.

## 0.1.0-beta.2 – 4. Dezember 2026

- Live-Transkript und prozentualer Fortschritt in der Auftragsansicht, einschliesslich
  Sprechererkennung, automatischem Nachführen und Wiederaufnahme nach einem Neuladen.
- Aufgeräumte Navigation mit hervorgehobener neuer Transkription, gebündelten
  Einstellungen und aktiver Bereichsmarkierung auch auf Transkriptseiten.
- Debian 13 (Trixie) als Basis für die Anwendungscontainer und PostgreSQL 17,
  einschliesslich Testdatenbank. PostgreSQL bleibt bei Version 17.
- Python von 3.12 auf 3.14.10 aktualisiert. Python 3.15 benötigt noch passende
  offizielle Binärpakete für den vollständigen Audio-Stack; siehe
  [Versionswahl](docs/installation.md#container-basis).
- Worker-Build prüft zusätzlich echtes WAV-/MP3-Decoding mit TorchCodec und
  faster-whisper. Die Abhängigkeitsberichte nennen die Debian-Version ausdrücklich.
- [Upgrade-Anleitung](docs/upgrading-trixie.md) für bestehende Bookworm-Datenbanken;
  lokale Compose-Overrides bleiben ausserhalb von Git und Docker-Buildkontext.

## 0.1.0-beta.1 – erste Beta

### Quellcodeangebot und Modellnachweise

- Öffentlicher Quellcode-Download des jeweiligen Docker-Builds im Seitenfuss;
  Betriebsdaten und Geheimnisse sind vom Archiv ausgeschlossen.
- Geprüfte Revisionen der beiden Whisper-Modelle sowie erhaltene Modellkarten,
  MIT-/CC-BY-4.0-Lizenztexte und Namensnennungen.
- Installierte Python-/Debian-Abhängigkeiten und FFmpeg-Builddaten als CI-Artefakte.

### Sicherheitskorrekturen

- Flask, cryptography, Requests, PyJWT und Pillow auf korrigierte Versionen
  aktualisiert; dazu kompatible MSAL-Version sowie aktuelle Build-/Testwerkzeuge.
- Installierte Python-Pakete werden in CI gegen veröffentlichte Advisories geprüft.
  Bekannte, eng begrenzte Worker-Ausnahmen sind in [security-review.md](docs/security-review.md) dokumentiert.

### Installation und Build

- CPU-Versionen von PyTorch, Torchaudio und TorchCodec bleiben auch beim
  Installieren der noScribe-Abhängigkeiten festgelegt. Eine neuere Unterabhängigkeit
  konnte zuvor PyTorch unbemerkt durch ein CUDA-Paket ersetzen.
- Der Worker-Build prüft Paketkonsistenz und native CPU-Imports. Ein eigener
  CI-Job baut den echten Worker zusätzlich zu den Integrationstests.

### Vorbereitung einer öffentlichen Veröffentlichung

- AGPL-3.0-only für den eigenen Projektinhalt ausdrücklich festgelegt, mit
  SPDX-Kennzeichnungen, Lizenzprüfung in CI und Hinweisen in den Container-Images.
- Drittmaterial separat abgegrenzt; Quellcodeangebot der betriebenen Version in
  die Veröffentlichungskriterien aufgenommen.
- Dokumentation für unabhängige Installationen, Betrieb und Entwicklung aufgeteilt.
- Interne Betriebsprotokolle aus der aktuellen Projektdokumentation entfernt.
- Neutrale Standarddomain `audio.test`; bestehende Installationen müssen ihre
  bisherige Domain ausdrücklich über `APP_DOMAIN` beibehalten.
- Upload-Hilfsprogramm verlangt beim Senden eine ausdrücklich gewählte Server-Origin.
- GitHub Actions für Integrationstests und Secret-Scans; Dependabot für direkte
  Python-, Docker- und Actions-Abhängigkeiten.
- Beitrags-, Sicherheits-, Lizenz- und Veröffentlichungshinweise ergänzt.

### Bereits implementierte Anwendungserweiterungen

- `large-v3-turbo` als Standard und `small` als schnelle MCP-Modelloption.
- Datei- und modellgebundene Freigaben für lokale MCP-Uploads.
- Neutrale Weboberfläche mit konfigurierbarem Namen, Untertitel, Logo und Farben.
- README mit vollständiger Betreiberkonfiguration und Getting Started für die erste Transkription.

Release-Umfang, Installation und bekannte Grenzen: [Beta-Notizen](docs/beta-release.md).
