<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Drittkomponenten

Der eigene Projektinhalt steht unter **AGPL-3.0-only**; der Geltungsbereich steht
in [LICENSING.md](LICENSING.md), der vollständige Text in [LICENSE](LICENSE).
Diese Lizenzwahl ist keine Neulizenzierung von Drittmaterial. Die Lizenzen der
aufgerufenen Software, eingebundenen Dateien und heruntergeladenen Modelle bleiben
separat massgebend. Das Repository enthält keine Modellgewichte.

| Komponente | Verwendung / Herkunft |
|---|---|
| [noScribe](https://github.com/kaixxx/noScribe) | Transkriptionsprozess; GNU GPL v3 oder später. Dockerfile fixiert den Quellstand; Quellcode und Lizenz liegen im Worker-Image unter `/opt/noscribe`. Der Build passt den Aufruf zum Laden der Sprechermodelle mit [secure_speaker_models.py](scripts/secure_speaker_models.py) an. |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) / [CTranslate2](https://github.com/OpenNMT/CTranslate2) | Whisper-Inferenz; Abhängigkeiten der noScribe-Laufzeit. |
| [Whisper](https://github.com/openai/whisper) | Basis der verwendeten Sprachmodelle. |
| [large-v3-turbo-Konvertierung](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo) | Standardmodell; Modellkarte und Lizenz des Modell-Repositories beachten. |
| [small-Konvertierung](https://huggingface.co/Systran/faster-whisper-small) | Schnelles Modell; Modellkarte und Lizenz des Modell-Repositories beachten. |
| [pyannote.audio](https://github.com/pyannote/pyannote-audio) | Optionale Sprechererkennung. Code und eingesetzte Modelle können unterschiedliche Lizenzbedingungen haben. |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp), [yt-dlp-ejs](https://github.com/yt-dlp/ejs) und [Deno](https://github.com/denoland/deno) | Ermittlung der YouTube-Formate im Worker. |
| [m3u8](https://github.com/globocom/m3u8) | Lesen der HLS-Medienlisten für den segmentweisen HTTPS-Abruf. |
| [FFmpeg](https://ffmpeg.org/legal.html), PyAV, PyTorch / Torchaudio / TorchCodec | Audioverarbeitung und ML-Laufzeit. Die Bedingungen hängen teilweise vom konkreten Build ab. |
| [Swagger UI](https://github.com/swagger-api/swagger-ui) | Lokal eingebundene API-Dokumentation. Version, Paket-Prüfsumme, LICENSE und NOTICE liegen in `app/static/vendor/swagger-ui/`. |
| [Segno](https://github.com/heuer/segno) | Erzeugt den QR-Code für die lokale MFA-Einrichtung auf dem Server. BSD-3-Clause, Lizenztext im installierten Python-Paket. |
| Flask, SQLAlchemy, Alembic, MSAL, MCP SDK und weitere Python-Pakete | Fixierte direkte Versionen in `requirements*.txt`; jeweilige Lizenzinformationen in den installierten Paketen. |
| PostgreSQL und Caddy | Eigenständige Containerdienste mit eigenen Lizenzen. |

## Für die erste Quellcode-Beta geprüfte Modellstände

| Bestandteil | Fixierter Stand | Lizenz / erhaltene Hinweise |
|---|---|---|
| noScribe 0.8 | `03d4d181b00bb1a6e1a1c3a1cf9e6ee082c32836` | GPL-3.0-or-later laut `noScribe/main.py`; `LICENSE.txt` im Upstream-Archiv bleibt im Worker erhalten. |
| Dropbox Dash large-v3-turbo | `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf` | MIT laut Modellkarte; Basisgewichte von OpenAI/Whisper. |
| SYSTRAN small | `536b0662742c02347bc0e980a01041f333bce120` | MIT laut Modellkarte; Basisgewichte von OpenAI/Whisper. |
| pyannote Community-1, Segmentation/PLDA | Aus dem oben fixierten noScribe-Archiv | CC BY 4.0 laut mitgelieferter Modellkarte. Urheber und Quellen in `app/model_licenses/README.md`. |
| WeSpeaker VoxCeleb ResNet34-LM | Aus dem oben fixierten noScribe-Archiv | CC BY 4.0 laut `pyannote/embedding/README.md`; nicht mit der MIT-Code-Lizenz von pyannote verwechseln. |
| Swagger UI | `swagger-ui-dist` 5.33.1 | Apache-2.0 plus enthaltene Abhängigkeitshinweise; Paket-Prüfsumme in der mitgelieferten `VERSION`. |

Die Modellvorbereitung lädt für die beiden Standardmodelle genau diese Revisionen
und bewahrt Modellkarten und vorhandene Lizenz-/NOTICE-Dateien auf. Der mitgelieferte
Whisper-Lizenztext wird zusätzlich im Modellverzeichnis abgelegt. Ein älterer Cache
wird einmal mit dem geprüften Stand abgeglichen. Benutzerdefinierte Repositories
über `NOSCRIBE_MODEL_REPO` sind nicht Teil dieser Lizenzprüfung.

Die ursprünglichen Lizenztexte und Namensnennungen stehen unter
[`app/model_licenses/`](app/model_licenses/README.md). Modellgewichte werden im
Quellcode-Release nicht mitgeliefert; das Worker-Image lädt noScribe samt dessen
Sprechererkennungsmodellen beim Build, Whisper-Modelle bei der Vorbereitung.

## Tatsächlich aufgelöste Laufzeitpakete

CI erzeugt zu jedem geprüften Build `application-dependencies.json`,
`worker-dependencies.json` und `ffmpeg-build.txt` als herunterladbare Artefakte.
Sie dokumentieren die tatsächlich installierten Python-/Debian-Versionen,
deklarierte Lizenzmetadaten und Prüfsummen auffindbarer Lizenztexte. Das Werkzeug
`scripts/dependency_inventory.py` läuft auch direkt in den gebauten Images.
Die Rohdaten ersetzen keine Prüfung einer späteren Binärdistribution.

Bei der Prüfung der ersten Beta wurden leere Lizenz-Metadaten anhand der Dateien
in den Originalpaketen ergänzt: die pyannote-Codepakete und deren SDK sowie
pytorch-metric-learning verwenden MIT, TorchCodec BSD-3-Clause und QueryableList
LGPL-2.1. primePy 1.3 deklariert MIT im Paketklassifikator, liefert im Wheel aber
keinen Lizenztext mit. Vor einer eigenen Weitergabe fertiger Images ist dessen
Originaltext zusätzlich zu übernehmen. Dieser Release verteilt diese Pakete nicht.

FFmpeg im Debian-Image wird mit GPL-Komponenten gebaut; PyAV kann eigene FFmpeg-
Bibliotheken mitliefern. Deshalb nicht pauschal sämtliche Audio-Bibliotheken als
LGPL deklarieren. Debian-Lizenzdateien unter `/usr/share/doc/*/copyright` und die
Lizenzverzeichnisse der Python-Pakete bleiben in den Images erhalten. PostgreSQL
(PostgreSQL License) und Caddy (Apache-2.0) werden als eigenständige offizielle
Images bezogen und nicht als Projekt-Release weiterverteilt.

Vor der Weitergabe gebauter Images auch die darin enthaltenen Pakete, Modellgewichte,
Lizenztexte und gegebenenfalls erforderlichen Quellangebote berücksichtigen. Ein
separater Prozess allein beantwortet nicht alle Lizenzfragen einer Distribution.

Die Anwendung enthält kein Betreiberlogo. Betreiber können Name, Farben und ein
eigenes Logo konfigurieren; Rechte an solchen Logos bleiben beim jeweiligen
Rechteinhaber. Die Herkunft des Projekts ist davon unabhängig.
noScribe, Microsoft und OpenAI sind eigenständige Projekte bzw. Anbieter. Die Nennung
impliziert keine offizielle Partnerschaft oder Unterstützung dieser Anwendung.

Der Eingangsleser unter `/opt/media-reader` entsteht separat aus der signierten
Debian-Quellversion von FFmpeg, die beim Build in `SOURCE_VERSION` gespeichert
wird. Die Buildoptionen stehen in [build_media_reader.sh](scripts/build_media_reader.sh).
Die Kopie des LGPL-2.1-Lizenztexts liegt bei den beiden Programmen.
