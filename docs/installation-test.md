<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Installationstest vom 26. November 2026

Geprüfter Anwendungsstand: `ef8dddb0c7ed50886e76eb1285a9ff2085ae1a82`.
Die Installation wurde in einer neuen Debian-VM mit eigener Datenbank, neuen
Geheimnissen und einer separaten Single-Tenant-Entra-App durchgeführt. Es wurden
keine Aufnahmen oder Anmeldedaten einer bestehenden Installation übernommen.

## Umgebung

- Debian 13, x86-64, 4 virtuelle CPUs, 16 GiB RAM und 100 GiB Datenträger.
- Docker Engine 29.10.1, Compose 5.8.0; CPU-Worker ohne GPU.
- Öffentliches HTTPS über Caddy und Traefik zum Caddy der Anwendung.
  Beide internen HTTPS-Verbindungen prüfen das jeweilige Zertifikat.
- Entra-Rollen `Audio.User` und `Audio.Admin`, erforderliche Benutzerzuweisung.

Die VM stammt aus einem neuen Packer-Template. Beim Template-Build musste das
Verzeichnis `/run/sshd` vor der SSH-Konfigurationsprüfung ergänzt werden. Die
Korrektur ist in der Vorlage enthalten; ein zweiter vollständig unbeaufsichtigter
Template-Build wurde noch nicht durchgeführt. Die App-Installation selbst erfolgte
aus einem Git-Archiv des oben genannten Commits.

## Bestandene Prüfungen

- Alle sieben laufenden Compose-Dienste sind gesund.
- 218 Integrationstests auf einer isolierten PostgreSQL-Datenbank bestanden.
- GitHub CI: Integration tests, Worker CPU build und Secret scan erfolgreich.
- Native CPU-Bibliotheken laden: PyTorch 2.11.0+cpu, Torchaudio 2.11.0+cpu,
  TorchCodec 0.13.0+cpu.
- Anmeldung mit dem zugewiesenen Entra-Administratorkonto und Zugriff auf die
  Verwaltungsansicht.
- Upload eines 20-sekündigen öffentlichen Schweizerdeutsch-Demoausschnitts über
  den Browser; erfolgreiche Verarbeitung mit `large-v3-turbo` und automatischer
  Sprechererkennung.
- TXT-, HTML- und Originaldownload im angemeldeten Browser. Das heruntergeladene
  Original stimmt per SHA-256 mit dem Upload überein; beide Transkriptexporte
  enthalten die erkannte Sprache und Sprecherkennzeichnung.
- Konsistente Sicherung bei gestoppten schreibenden Diensten und anschliessende
  Wiederherstellung in isoliertes PostgreSQL ohne öffentliche Ports oder Worker.
  Alle 11 Tabellen stimmen in Anzahl und Inhaltsprüfsumme überein; 14 Dateien
  stimmen per SHA-256 überein. Enthalten sind ein abgeschlossener Auftrag und ein
  Transkript. Die wiederhergestellte Entra-Konfiguration lässt sich entschlüsseln.
  Die Sicherung wurde verschlüsselt ausserhalb der VM aufbewahrt.
- Neustart der vollständig installierten VM: geänderte Boot-ID, Docker automatisch
  aktiv, alle sieben Dienste wieder gesund, keine fehlgeschlagenen systemd-Units.
  Die bestehende Browsersitzung und das fertige Transkript bleiben erhalten.

## Inferenzmessung

Separater direkter Aufruf des echten noScribe-Prozesses mit demselben 20-sekündigen
Ausschnitt, bereits geladenen Modellen und deutscher Sprachauswahl:

| Modell | Sprechererkennung | Laufzeit |
|---|---|---:|
| `small` | ausgeschaltet | 10,5 s |
| `large-v3-turbo` | ausgeschaltet | 18,3 s |
| `large-v3-turbo` | automatisch | 33,8 s |

Das sind einzelne Funktionsmessungen, kein repräsentativer Qualitätsbenchmark
oder Leistungsversprechen. Lange Aufnahmen, parallele Last und weitere
Sprachen wurden hier nicht geprüft. Die Integrationstests ersetzen Microsoft-
Antworten und Inferenz; die oben aufgeführten Browser- und Inferenztests verwenden
die echte neue Installation.

## Noch nicht durch diesen Test abgedeckt

- Ein normaler `Audio.User` sowie ein nicht zugewiesenes Konto im echten Mandanten;
  die Rollen- und Besitzerprüfungen werden durch Integrationstests abgedeckt.
- OneDrive-/SharePoint-Import und dessen delegierte Berechtigungen im neuen Mandanten.
- Erneute MCP-OAuth-Verbindung eines KI-Clients und Webhook-Zustellung im neuen Umfeld.
- Last-, Langzeit- und Ausfalltests sowie automatische Zertifikatserneuerung.
- Ein regelmässiger Offsite-Backup-Betrieb mit Aufbewahrungsplan. Der manuelle
  Wiederherstellungstest ersetzt diesen nicht.

Öffentliche Freigabekriterien bleiben in [releasing.md](releasing.md) dokumentiert.

## Ergänzende Beta-Prüfung vom 4. Dezember 2026

Der öffentliche Beta-Kandidat ergänzt das Quellcodeangebot, fixierte Modellrevisionen
und aktualisierte Python-Abhängigkeiten. 237 Integrationstests bestehen auf einer
frischen isolierten PostgreSQL-Datenbank im lokalen Docker-Testlauf und auf Linux
in GitHub Actions. Die Branding-Erweiterung ergänzt Tests für neutrale Vorgaben, eigene Namen und
Farben, Logo-Auslieferung, Pfadgrenzen und ausgeschlossene Dateitypen.
Geprüft werden zusätzlich die Archivgrenzen, anonymer Quellcode-
Download, Modell-Lizenzhinweise und die Begrenzung der Sicherheitsausnahmen.

CI baut den vollständigen x86-64-CPU-Worker, prüft native Bibliotheken und
`noScribe --help` und erfasst die tatsächlich installierten Abhängigkeiten.
Die [Sicherheitsbewertung](security-review.md) dokumentiert bekannte Einschränkungen.

Diese Ergänzung ist kein erneuter vollständiger VM- oder Entra-Livetest. Insbesondere
die aktualisierte MSAL-Version und der erste Download der fixierten Modellrevisionen
wurden noch nicht gemeinsam im bestehenden Referenzmandanten durchgespielt. Die
obigen echten Login-/Inferenzmessungen gelten für den dort genannten November-Stand.
