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

| Meldungen | Befund in den Images | Vorgehen |
|---|---|---|
| [CVE-2026-115490](https://security-tracker.debian.org/tracker/CVE-2026-115490) und [CVE-2026-116375](https://security-tracker.debian.org/tracker/CVE-2026-116375) | Die Fehler liegen im TLS-1.3-Handshake von Mbed TLS auf Client- bzw. Serverseite. In den drei geprüften Images ist aus diesem Debian-Quellpaket nur die Kryptobibliothek `libmbedcrypto16` installiert. Debian liefert die TLS-Implementierung separat in `libmbedtls21`. | Für die gemeldete Debian-Bibliothek spricht der Paketinhalt gegen eine Betroffenheit. Für eine produktspezifische Erklärung vor einer Freigabe auch separat gebündelte oder statisch eingebundene TLS-Implementierungen prüfen. Eine solche Erklärung an die geprüften Image-Digests binden. [Debian-Paketinhalt](https://packages.debian.org/trixie/amd64/libmbedcrypto16/filelist) · [TLS-Bibliothek](https://packages.debian.org/trixie/amd64/libmbedtls21/filelist) · [Upstream-Korrekturen](https://github.com/Mbed-TLS/mbedtls/releases/tag/mbedtls-3.6.8) |
| [CVE-2026-6653](https://security-tracker.debian.org/tracker/CVE-2026-6653) | Debian stuft den Fehler im XML-Parser als gering ein und plant dafür kein separates Sicherheitsupdate. FFprobe lädt `libxml2` beim Prüfen fremder Mediendateien und unterstützt XML-basierte Formate. Die Beschränkung auf die Protokolle `file,pipe` lässt lokale XML-Verarbeitung zu. | Als Release-Blocker behandeln. Einen korrigierten Trixie-Build verwenden, sobald verfügbar. Für eine frühere Freigabe müssten wir die XML-Verarbeitung für fremde Eingaben in sämtlichen Prüf- und Dekodierpfaden ausschliessen und die unterstützten Audioformate erneut testen. |

Beim Worker gibt es einen zusätzlichen Befund ausserhalb des Debian-Inventars.
In ONNX Runtime 1.32.0 enthalten die native Bibliothek und die Python-Bindung
Zeichenketten aus dem TLS-1.3-Handshake von Mbed TLS. Das ist im ARM64-Image
und im x86-64-Wheel für Python 3.14 nachweisbar. Version und Erreichbarkeit des
eingebetteten TLS-Codes lassen sich daraus allein nicht bestimmen. Vor einer
Ausnahme für den Worker den Build des Wheels prüfen oder ein vom Hersteller
bestätigtes korrigiertes Wheel verwenden. [ONNX-Runtime-Pakete](https://pypi.org/project/onnxruntime/1.32.0/#files)

Für diese drei Meldungen gilt die bestehende Sperre im Container-Scan. Vor dem
nächsten Release die Paketstände, den Debian-Tracker und die aktuellen Scanberichte
erneut abgleichen.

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
