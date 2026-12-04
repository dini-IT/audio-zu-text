<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Lizenzierung

Der eigene Projektinhalt von **Audio-zu-Text** wird unter der
**GNU Affero General Public License, Version 3 ausschliesslich** veröffentlicht.
Die eindeutige SPDX-Kennung ist **`AGPL-3.0-only`**. Es wird keine zusätzliche
Freigabe für spätere Lizenzversionen erteilt.

Das umfasst den eigenen Anwendungscode, Tests, Skripte, Konfigurationen,
Dokumentation und eigene Assets im Repository.
Die Rechte verbleiben bei den jeweiligen Urhebern. Der unveränderte, vollständige
Lizenztext steht in [LICENSE](LICENSE).

> The original project content of Audio-zu-Text is free software:
> you can redistribute it and/or modify it under the terms of the GNU Affero
> General Public License as published by the Free Software Foundation,
> version 3 only. It is distributed WITHOUT ANY WARRANTY; without even the
> implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
> See LICENSE for the full terms. Separately identified third-party material
> remains under its original license.

## Zuordnung zu Dateien

Eigene Textdateien tragen einen Kommentar mit
`SPDX-License-Identifier: AGPL-3.0-only`. Bei Formaten ohne Kommentare steht der
Hinweis in der zugehörigen Datei mit der Endung `.license`, zum Beispiel
`app/openapi.json.license`.

Der Standard-Lizenztext in `LICENSE` wird nicht mit einer Projekt-Kopfzeile
verändert. Insbesondere betrifft die darin genannte Free Software Foundation
den Lizenztext und ist keine Angabe zur Urheberschaft dieser Anwendung.

## Drittmaterial und Benutzerinhalte

- `app/static/vendor/swagger-ui/` enthält Drittmaterial. Dort gelten die
  mitgelieferten `LICENSE`, `NOTICE` und `swagger-ui-bundle.js.LICENSE.txt`.
  `VERSION` dokumentiert die Herkunft und lokale Anpassungen. Diese Hinweise
  müssen bei einer Weitergabe erhalten bleiben.
- noScribe, Python-Pakete, Systempakete, Container-Basisimages und heruntergeladene
  Modelle behalten ihre eigenen Lizenzen. Die Lizenz dieser Anwendung ersetzt
  diese Bedingungen nicht. Siehe [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Hochgeladene Aufnahmen, erzeugte Transkripte und andere Benutzerinhalte werden
  durch die Nutzung der Anwendung nicht unter die Projektlizenz gestellt.
- Die unveränderten Lizenztexte unter `app/model_licenses/` sind Drittmaterial:
  Whisper unter MIT, die Sprechererkennungsmodelle unter CC BY 4.0.
  Herkunft und Namensnennung stehen in der dortigen README-Datei.

Das Repository enthält kein Betreiberlogo. Über die Branding-Konfiguration
eingebundene Logos bleiben Material des jeweiligen Betreibers und erhalten durch
die Einbindung keine neue Lizenz. Die Projektlizenz verleiht keine Markenrechte
an Namen oder Zeichen der Betreiber.

## Veröffentlichung und Betrieb

Bei einer Weitergabe Lizenztext und vorhandene Hinweise beilegen und die
Anforderungen der AGPL an den zugehörigen Quellcode beachten. Beim Betrieb einer
geänderten Version über ein Netzwerk sieht Abschnitt 13 ein deutliches Angebot
des zugehörigen Quellcodes an die damit interagierenden Benutzer vor.

Jeder Docker-Build legt den verwendeten Projektquellcode samt Build-Dateien,
Dokumentation und Lizenzhinweisen als Archiv im Image ab. Der sichtbare Link
«Quellcode · AGPL-3.0» im Seitenfuss bietet dieses Archiv über `/source` auch ohne
Anmeldung an. Es funktioniert unabhängig von der Sichtbarkeit des GitHub-Repositories.
`SOURCE_MANIFEST.json` im Archiv enthält die SHA-256-Prüfsummen seiner Quelldateien.
Zugangsdaten, Laufzeitdaten, Aufnahmen und die Git-Historie sind nicht enthalten.

Nach lokalen Änderungen alle betroffenen Images aus demselben Stand neu bauen.
Bei zusätzlichen Quellverzeichnissen die Archiv-Auswahlliste in
`scripts/build_source_archive.py` ergänzen und prüfen. Änderungen per Bind-Mount
oder direkt im laufenden Container können vom eingebetteten Archiv abweichen;
solche Installationen müssen ein eigenes vollständiges Angebot bereitstellen.
Die erste Beta veröffentlicht Quellcode, keine fertigen Container-Images oder
Modellgewichte. Die Weitergabe solcher Binärpakete benötigt eine eigene Prüfung
einschliesslich der Drittkomponenten und ihrer Quellcodeanforderungen.

Die Images enthalten die Projekt-Lizenzhinweise unter
`/usr/share/doc/audio-zu-text/`. Das Beilegen dieser Hinweise allein ersetzt kein
gegebenenfalls erforderliches Quellcodeangebot. Weitere Schritte stehen in
[docs/releasing.md](docs/releasing.md).

Referenzen: [AGPL-3.0-only bei SPDX](https://spdx.org/licenses/AGPL-3.0-only.html)
und der verbindliche [Lizenztext, insbesondere Abschnitt 13](LICENSE).
