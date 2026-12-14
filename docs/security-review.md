<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Sicherheitsprüfung

## Inferenz-Worker vom 14. Dezember 2026

Der Worker verwendet PyTorch 2.15.0+cpu, TorchAudio 2.11.1+cpu, TorchCodec
0.13.0+cpu, lightning und pytorch-lightning 2.6.6 sowie setuptools 84.2.1.
[TorchAudio 2.11](https://github.com/pytorch/audio) unterstützt neuere PyTorch-Versionen.
Der Build prüft CPU-Betrieb, Resampling und WAV-/MP3-Decodierung.

Die bisherigen fünf Ausnahmen sind entfernt. Die CI prüft die installierten
Python-Pakete gegen PyPI und blockiert bei aktiven Meldungen oder fehlenden
Metadaten. Das deckt weder Systempakete noch alle möglichen Schwachstellen ab.

- [CVE-2026-58659](https://github.com/advisories/GHSA-qqmf-gpg7-g8gw) ist ab
  Lightning 2.6.6 behoben. Bei [CVE-2026-31221](https://github.com/advisories/GHSA-75m9-98v2-hjpm)
  liegt 2.6.6 ausserhalb des gemeldeten Bereichs. GitHub nennt keine explizite Fix-Version.
- PyTorch und setuptools liegen ausserhalb der betroffenen Bereiche von
  [CVE-2025-3000](https://github.com/advisories/GHSA-rrmf-rvhw-rf47),
  [CVE-2026-59890](https://github.com/advisories/GHSA-h35f-9h28-mq5c) und
  [GHSA-xmj3-9gf7-h52w](https://github.com/advisories/GHSA-xmj3-9gf7-h52w).

### Vertrauen in die Sprechermodelle

Der [Adapter](../scripts/secure_speaker_models.py) prüft beim Bau des Images und
vor jedem Laden die SHA-256-Werte von Konfiguration, Segmentierung, Embedding und
beiden PLDA-Dateien. Die Dateien liegen unter `/opt/noscribe/pyannote` ausserhalb
des beschreibbaren Whisper-Caches. Bei Abweichungen bricht der Vorgang ab.
Bei einem noScribe-Update müssen die Aufrufstelle und die Modellquellen erneut
geprüft werden, bevor die festgelegten Prüfsummen angepasst werden.

Der Worker erzwingt `TORCH_FORCE_WEIGHTS_ONLY_LOAD=1`. Nur beim Laden dieser
geprüften Modelle erlaubt [PyTorch](https://docs.pytorch.org/docs/stable/notes/serialization)
zusätzlich die pyannote-Typen `Problem`, `Resolution` und `Specifications`.
Die Prüfung setzt ein vertrauenswürdiges Worker-Image voraus. Sie erlaubt keine
beliebigen fremden Checkpoints.

Die CI testet die automatische Sprechererkennung auf AMD64 und ARM64 mit dem
deutschen Hörbeispiel und einem englischen Dialog aus zwei synthetischen Stimmen.
Der Test verlangt den erfolgreichen Abschluss von noScribe, erkannte Wörter und
jeweils die erwartete Anzahl verschiedener Sprecherkürzel.

## Historische Prüfung der Beta-Releases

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
Debian-/FFmpeg-Pakete sind im Inventar erfasst, aber dieser Python-Scan ist kein
vollständiger Betriebssystem- oder Container-Schwachstellenscan.

## Erneute Bewertung für Beta 2

Am 4. Dezember 2026 wurden die unten verlinkten Advisories erneut geprüft.
Die betroffenen PyTorch-/Lightning-/setuptools-Versionen und die Vertrauensgrenze
für Modell-Checkpoints bleiben unverändert. Navigation und Live-Vorschau schaffen
keinen Uploadweg für Python-Code oder Modelle. Die bestehende Bewertung bleibt
deshalb auf den beschriebenen Linux-Containerbetrieb begrenzt; sie ist keine
Behebung der gemeldeten Schwachstellen. Die Ausnahmeliste und ihr Ablaufdatum
werden nicht erweitert. Frische CI-Auditberichte gehören zum Validierungsarchiv
von Beta 2; neue oder nicht zugeordnete Meldungen blockieren die Veröffentlichung.

Die damaligen Ausnahmen betrafen die fünf oben aufgeführten Meldungen.
Sie galten für die Linux-Container mit PyTorch 2.11.0+cpu, Lightning 2.5.5 und
setuptools 81.0.0 und waren bis 31. Januar 2027 befristet.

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
