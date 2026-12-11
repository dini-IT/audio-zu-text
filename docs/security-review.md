<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Sicherheitsprüfung der Beta-Releases

Geprüft am 4. Dezember 2026. Dies ist eine dokumentierte Release-Prüfung, kein
Penetrationstest und keine Zusage vollständiger Schwachstellenfreiheit.

## Behobene Abhängigkeitshinweise

Beta 1 aktualisierte Flask auf 3.1.3, cryptography auf 50.0.2, Requests auf 2.33.0,
PyJWT auf 2.15.1 und Pillow auf 13.0.0. MSAL 1.39.0 erlaubt die korrigierte
cryptography-Version. Beta 1 verwendete Python 3.12; Beta 2 verwendet Python 3.14.10
und Debian 13 (Trixie). Auch die Build-/Testwerkzeuge pip
(26.2), setuptools (81.0.0) und pytest (9.0.3) werden aktualisiert. Grundlage sind die veröffentlichten
Advisories zu den installierten Versionen, nicht lediglich neue Versionsnummern.

CI prüft die tatsächlich installierten Python-Pakete gegen die PyPI-Advisories,
ohne diese Pakete für den Scan zu aktualisieren. Fehlende Metadaten, Netzwerkfehler
und neue nicht freigegebene Funde lassen die Prüfung fehlschlagen. CPU-Wheels
werden anhand der entsprechenden öffentlichen PyTorch-Version abgeglichen.

## Containerprüfung

Trivy erstellt aus den gebauten Produktionsimages für Web, MCP und Worker je eine
CycloneDX-Stückliste der Betriebssystempakete. Ein eigener CI-Check gleicht alle drei
mit einer frisch geladenen Schwachstellendatenbank ab. Kritische Funde sowie hohe
Funde mit verfügbarer Korrektur blockieren den Check. Die JSON-Berichte enthalten
auch die übrigen Funde. Eine fehlende oder unlesbare Stückliste, ein unerkanntes
Debian-Inventar oder eine nicht verfügbare Datenbank lassen den Check fehlschlagen.
Die befristeten Ausnahmen des Python-Audits gelten ausschliesslich für dieses Audit.

Jeden Montag prüft GitHub die veröffentlichten OS-Stücklisten des jüngsten stabilen
Releases erneut. Für v0.1.0 existieren noch keine solchen Stücklisten. Hier prüft der
Workflow einen frischen Build des Release-Tags. Dessen Pakete können vom ursprünglichen
Build abweichen. Berichte stehen beim jeweiligen Lauf als Artefakte zur Verfügung.

### Offene Trixie-Meldungen vom 6. Dezember 2026

Im gemeinsamen Image gelten für die OpenSSL-Pakete mindestens
`3.5.10-1~deb13u1` und für `libzstd1` mindestens `1.5.7+dfsg-1+deb13u1`.
Der Worker installiert `filelock` 4.3.3 aus PyPI nach den PyTorch-CPU-Paketen.
Für drei weitere Meldungen führt Debian Trixie weiterhin als betroffen.

#### Mbed TLS im Worker

**ONNX Runtime 1.32.0 enthält Mbed TLS 3.6.5.** In beiden mit PyPI-Prüfsummen
abgeglichenen CPython-3.14-Linux-Wheels (ARM64 und x86-64, ORT-Commit `fab30a4`)
enthalten sowohl `libonnxruntime` als auch die Python-Bindung den vcpkg-Buildpfad
`mbedtls/src/v3.6.5-9a14cad72c.clean` für die TLS-1.3-Client- und -Servermodule.
Das Wheel enthält auch das curl-Backend für Mbed TLS. Diese Kopie ist unabhängig
von Debians `libmbedcrypto16`, das nur die Kryptobibliothek liefert. Der reine
OS-Scan erfasst die eingebettete Kopie nicht. [PyPI-Wheels](https://pypi.org/project/onnxruntime/1.32.0/#files) · [Debian-Paketinhalt](https://packages.debian.org/trixie/amd64/libmbedcrypto16/filelist) · [ONNX-Telemetrie](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md)

Für die Laufzeitprüfung wurde der ARM64-Worker aus PR-Commit `77635e8` mit
synthetischer Sprache und lokal vorhandenen Modellen ohne externes Netzwerk
gestartet. Ein lokaler TLS-Beobachter mit Positivkontrolle zählte ClientHello-
Nachrichten für den Microsoft-Telemetriehost. Es wurde keine Nutzlast erhoben.

| Prüfung | Standardeinstellung | `ORT_DISABLE_TELEMETRY=1` vor Prozessstart |
|---|---|---|
| Sprachaktivitätserkennung mit lokalem Silero-Modell und CPU-Provider | Inferenz erfolgreich, ein TLS-Verbindungsversuch | Inferenz erfolgreich, kein Versuch |
| Vollständige Transkription mit `small`, ohne Sprechererkennung | Transkript erstellt, drei Versuche | Transkript erstellt, kein Versuch |

Auch `large-v3-turbo` mit automatischer Sprechererkennung lieferte im Test mit
deaktivierter Telemetrie ein Transkript ohne einen solchen Verbindungsversuch.
Bei einer Wiederholung des Standardlaufs mit einem auf TLS 1.3 beschränkten
lokalen Gegenüber folgte auf alle drei ClientHello-Nachrichten ein TLS-1.3-
ServerHello. In einem weiteren Kontrolllauf brach der Client die Verbindung
mit Zertifikatswarnungen ab. Mit dem nicht vertrauenswürdigen Testzertifikat
kam keine vollständige TLS-Sitzung zustande.

- **Client-Fund, CVE-2026-115490.** Über die standardmässig aktive Telemetrie erreicht
  ein normaler Auftrag den ausgehenden TLS-Client. Die lokale Inferenz benötigt diese
  Verbindung nicht. Das belegt einen relevanten Aufrufpfad. Eine erfolgreiche Ausnutzung
  oder die Übermittlung von Audio bzw. Transkript wurde nicht untersucht. [Herstellerhinweis](https://mbed-tls.readthedocs.io/en/latest/security-advisories/mbedtls-security-advisory-2026-11-tls-version-confusion/)
- **Server-Fund, CVE-2026-116375.** Der Worker holt Aufträge aus der Datenbank. Seine
  Konfiguration bietet keinen Mbed-TLS-Server mit SNI-basierter Clientauthentifizierung
  an. Auch die mitverfolgten Worker-Kindprozesse zeigten im Standardlauf keinen
  lauschenden TCP-Server. Für diesen Betriebsmodus ist kein betroffener Serverpfad
  nachgewiesen. [Herstellerhinweis](https://mbed-tls.readthedocs.io/en/latest/security-advisories/mbedtls-security-advisory-2026-11-tls-1-3-hrr-can-bypass-sni/)
- **Empfehlung.** Telemetrie im Worker vor dem ersten ONNX-Import mit
  `ORT_DISABLE_TELEMETRY=1` abschalten und als dauerhafte Korrektur ein Wheel
  mit nachgewiesen gepatchtem Mbed TLS einsetzen (in der 3.6-Reihe ab 3.6.8).
  Beide Massnahmen beim nächsten Wheel-Wechsel erneut prüfen.

#### XML bei fremden Mediendateien

**Die aktuelle Annahme schliesst XML-Verarbeitung nicht aus.** Uploads, MCP-Dateiimporte
und Microsoft-365-Importe übergeben die Originaldatei an `probe_audio`. Im Test
erkannte das dort verwendete Debian-FFprobe ein reguläres lokales DASH-Manifest
und lieferte eine Dauer. Geprüft wurde die Parser-Komponente, nicht ein Upload mit
der Endung `.mpd`. Später öffnet noScribe das Original erneut mit PyAV 16.0.1.
Dieses lehnte dasselbe Manifest ab. Zu diesem Zeitpunkt hat FFprobe den Inhalt
bereits verarbeitet. [Debian-Bewertung zu CVE-2026-6653](https://security-tracker.debian.org/tracker/CVE-2026-6653)

**Machbarkeitstest.** Ein isolierter Decoder aus den Trixie-Quellen von FFmpeg
`7:7.1.6-0+deb13u1` wurde ohne libxml2, Netzwerk und Manifest-Demuxer gebaut.
Seine dynamischen Bibliotheken waren libc und libm. Er wies dasselbe DASH-Manifest
ab. Je eine synthetische Aufnahme für AAC, AMR, FLAC, M4A, MP3, MP4, Ogg, Opus,
WAV, WebM und 3GP liess sich in Mono-PCM mit 16 kHz und 16 Bit überführen.
Aus den Samples entstand jeweils eine neue WAV-Datei mit genau den Chunks
`fmt ` und `data`. Alle elf WAV-Dateien bestanden `probe_audio` und die anschliessende
noScribe-Konvertierung. Der Test deckt je ein Codec-Beispiel pro Dateiendung ab.

**Voraussetzung für den produktiven Ausschluss des betroffenen Parsers.** Ein
solcher Decoder muss bei jedem Eingang vor der ersten Inhaltsprüfung stehen.
FFprobe und noScribe dürfen ausschliesslich die selbst erzeugte WAV-Datei
öffnen, auch bei Wiederholungen und bereits gespeicherten Originalen. Der Decoder
braucht eine isolierte Dateisicht sowie Grenzen für Laufzeit und dekodierte Grösse.
Vor der Umstellung die von Nutzern benötigten Codec- und Container-Varianten testen.
Bis zur Umsetzung oder einem korrigierten Trixie-Paket bleibt der XML-Fund offen.

Die Untersuchung ändert die Release-Sperre für die drei Meldungen nicht.

## Erneute Bewertung für Beta 2

Am 4. Dezember 2026 wurden die unten verlinkten Advisories erneut geprüft.
Die betroffenen PyTorch-/Lightning-/setuptools-Versionen und die Vertrauensgrenze
für Modell-Checkpoints bleiben unverändert. Navigation und Live-Vorschau schaffen
keinen Uploadweg für Python-Code oder Modelle. Die bestehende Bewertung bleibt
deshalb auf den beschriebenen Linux-Containerbetrieb begrenzt; sie ist keine
Behebung der gemeldeten Schwachstellen. Die Ausnahmeliste und ihr Ablaufdatum
werden nicht erweitert. Frische CI-Auditberichte gehören zum Validierungsarchiv
von Beta 2; neue oder nicht zugeordnete Meldungen blockieren die Veröffentlichung.

## Befristete Ausnahmen im Inferenz-Worker

Die getestete native Laufzeit bleibt auf torch 2.11.0+cpu, torchaudio 2.11.0+cpu,
torchcodec 0.13.0+cpu und Lightning/pytorch-lightning 2.5.5. Ein Wechsel dieses
Verbunds benötigt einen erneuten Test mit echten Aufnahmen und Sprechererkennung.
Die folgenden bekannten Meldungen werden nicht als behoben bezeichnet:

| Meldung | Voraussetzung und Bewertung für diese Anwendung |
|---|---|
| [CVE-2025-3000](https://github.com/advisories/GHSA-rrmf-rvhw-rf47) | Betrifft `torch.jit.script` mit problematischem Python-Code. Die Anwendung bietet keinen Upload oder Aufruf von Python-Code an; Benutzer liefern Audiodateien. |
| [CVE-2026-31221](https://github.com/advisories/GHSA-75m9-98v2-hjpm) | Unsichere Deserialisierung eines manipulierten Lightning-Checkpoints. Benutzer können keine Checkpoints übergeben; die Sprecher-Modelle kommen ausschliesslich aus dem fixierten noScribe-Quellstand. |
| [CVE-2026-58659](https://github.com/advisories/GHSA-qqmf-gpg7-g8gw) | Codeausführung durch präparierte Checkpoint-Hyperparameter. Gleiche Begrenzung auf vertrauenswürdige Modelle; der Fix ab Lightning 2.6.6 ist noch nicht mit der gebündelten Modell-Laderoutine validiert. |

Diese Bewertung ist eine Ableitung aus dem beschriebenen Angriffsweg und den
Schnittstellen der Anwendung. Sie gilt nicht, wenn Betreiber fremde Checkpoints,
Modell-Repositories oder geänderten Python-Code einbinden. Der Worker läuft als
unprivilegierter Benutzer ohne veröffentlichte Ports. Die Vertrauenswürdigkeit
der Softwarelieferkette bleibt eine Voraussetzung.

Die Ausnahmen sind in `scripts/audit_dependencies.py` auf genau diese Pakete,
Versionen und CVEs begrenzt und laufen am **31. Januar 2027** aus. Sie sind vor der
nächsten Beta erneut zu bewerten. Neue Meldungen sind davon nicht ausgenommen.

## Zwei nicht anwendbare Build-Meldungen unter Linux

PyTorch 2.11 verlangt `setuptools<82`. Version 81.0.0 behebt die zuvor ebenfalls
gefundene Pfadmanipulation CVE-2025-47273. Zwei neuere Meldungen bleiben für dieses
Paket sichtbar und werden für genau diese Version befristet eingeordnet:

- [CVE-2026-59890](https://github.com/advisories/GHSA-h35f-9h28-mq5c) betrifft
  Unicode-Normalisierung beim Erzeugen einer setuptools-Quelldistribution auf
  macOS APFS/HFS+. Die Container entstehen unter Linux; das Quellcodeangebot
  verwendet einen eigenen Archiv-Ersteller ohne setuptools oder MANIFEST.in.
- [GHSA-xmj3-9gf7-h52w](https://github.com/advisories/GHSA-xmj3-9gf7-h52w) betrifft
  Windows-Pfade bei der alten Wheel-Installation als Egg. Der unterstützte
  Linux-Container verwendet diesen Windows-Installationsweg nicht.

Diese Einordnung ist ebenfalls bis 31. Januar 2027 begrenzt. Sie gilt nur für
den dokumentierten Linux-Containerbetrieb, nicht für native Windows-/macOS-Builds.
Ein späteres Update der nativen Audio-Laufzeit soll auch diese Paketgrenze entfernen.

## Daten, Historie und Veröffentlichung

Gitleaks prüft die vollständige Git-Historie mit redigierter Ausgabe. Zusätzlich
wurden Betriebsnotizen, lokale Pfade, Autor-E-Mail-Adressen und Binärdateien geprüft.
Die öffentliche Beta beginnt mit einem bereinigten Git-Start; die frühere
interne Entwicklung bleibt separat privat archiviert. Das Quellcodearchiv enthält
keine Historie, Laufzeitgeheimnisse, Aufnahmen oder Sicherungen; ein eigener Test
prüft diese Grenze und die Ablehnung von Symlinks.

Das öffentliche Repository soll private Sicherheitsmeldungen, Pflichtprüfungen
für `main` und gesperrte Force-Pushes erhalten. Die laufenden Server werden durch
die Vorbereitung oder Veröffentlichung des Releases nicht automatisch aktualisiert.

## Medienpfad und Worker in 0.1.1

Die [Release-Notizen](release-0.1.1.md) beschreiben die Trennung von fremden
Dateien und Inferenz sowie die deaktivierte ONNX-Telemetrie. Bei einem Wechsel
der FFmpeg- oder ONNX-Version sind Formatannahme, Ablehnung von Manifesten,
reale Transkription und der ausgehende TLS-Pfad erneut zu prüfen.
