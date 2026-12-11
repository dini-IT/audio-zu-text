<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Beitragen

Fehler und konkrete Änderungsvorschläge können als Issue gemeldet werden. Für grössere
Änderungen zuerst Umfang und erwartetes Verhalten beschreiben. Sicherheitsprobleme
bitte gemäss [SECURITY.md](SECURITY.md) vertraulich melden.

## Entwicklungsablauf

1. Eigenen Branch erstellen und die Änderung auf eine Aufgabe begrenzen.
2. Bestehende Benutzertrennung, TLS-Prüfung, Uploadlimits und Idempotenz erhalten.
3. Für geändertes Verhalten passende Tests ergänzen; keine echten Kundendaten verwenden.
4. Dokumentation und gegebenenfalls `CHANGELOG.md` aktualisieren.
5. Pull Request mit Problem, resultierendem Verhalten und durchgeführten Prüfungen erstellen.

Fachlogik liegt überwiegend in `app/services.py`; HTTP-Routen und MCP-Werkzeuge rufen
sie auf. Datenbankänderungen erhalten eine Alembic-Migration. Neue Integrationen
sollen bestehende Besitzerprüfungen verwenden. Kein Code, der Anmeldedaten aus
Browserprofilen ausliest oder Zertifikatsprüfungen abschaltet.

## Integrationstests

```sh
docker compose -f compose.test.yaml up --build --abort-on-container-exit --exit-code-from tests
docker compose -f compose.test.yaml down
```

Der Test-Stack verwendet `noscribe_test` mit temporärer Datenbankhaltung und publiziert
keine Ports. Niemals Produktionsdatenbank oder Produktions-.env für Tests verwenden.
Die Tests decken u. a. Authentifizierung, Benutzertrennung, Uploads, MCP, Webhooks,
Modellwahl und Fehlerfälle der Worker ab. Der noScribe-Prozess und Microsoft-Antworten
werden kontrolliert ersetzt; FFprobe und PostgreSQL sind real.

Die Lizenzkennzeichnungen werden ohne zusätzliche Python-Pakete geprüft:

```sh
python3 scripts/check_licenses.py
```

Die Prüfung liest die mit Git erfassten Dateien. Neue Dateien zuerst mit `git add`
vormerken. Sie erkennt fehlende Kennzeichnungen und Drittanbieter-Hinweise,
ersetzt aber keine Prüfung der Lizenzkompatibilität neuer Abhängigkeiten.

## Codequalität

Im Git-Checkout mit Python 3 und Docker lokal denselben Check wie auf GitHub starten:

```sh
python3 scripts/check_quality.py
```

Ruff prüft alle Python-Dateien auf Syntaxfehler und undefinierte Namen. Für neue
und seit v0.1.0 bearbeitete Dateien gelten zusätzlich Lint-, Import- und Formatregeln.
So übernimmt jede Datei beim ersten Bearbeiten den gemeinsamen Stil. Ein flacher
Klon benötigt dafür die Historie bis v0.1.0 (`git fetch --unshallow`).
ShellCheck prüft die Shellskripte, actionlint die GitHub-Workflows samt Shellschritten.
Die Versionen sind über Image-Digests fixiert. Der Befehl schreibt keine Dateien.

Für Geheimnisse wird
[Gitleaks](https://github.com/gitleaks/gitleaks) verwendet:

```sh
gitleaks git . --redact --log-opts=--all
git diff --check
```

Ausnahmen nur für nachweislich synthetische Testwerte, mit möglichst engem Umfang.
Keine pauschale Freigabe von `tests/` oder ganzer Dateitypen.

## Echter noScribe-Test

`scripts/smoke_test.py` erzeugt synthetische Sprache mit FFmpeg (`flite` erforderlich)
und erstellt drei erkennbare Testaufträge im eigenen Konto. Er benötigt Python 3,
eine laufende Installation und eine selbst bereitgestellte aktive Entra-Sitzung:

```sh
SMOKE_BASE_URL=https://audio.test SMOKE_CA_FILE=tls/audio.test.crt SMOKE_COOKIE_FILE=/privater/pfad/sitzung.cookies python3 scripts/smoke_test.py
```

Cookie-Dateien gehören weder in Git noch in Issues. Der Test umgeht keine Anmeldung.
Er ist bewusst nicht Bestandteil der automatisch laufenden CI.

## Lizenz

Eigene Beiträge werden unter **AGPL-3.0-only** bereitgestellt. Mit einem Beitrag
bestätigst du, dass du ihn unter diesen Bedingungen einreichen darfst; eine
zusätzliche Contributor-Vereinbarung ist nicht vorgesehen. Geltungsbereich und
Drittmaterial sind in [LICENSING.md](LICENSING.md) beschrieben.

Neue eigene Dateien erhalten `SPDX-License-Identifier: AGPL-3.0-only` als
Kommentar am Dateianfang; ein vorhandener Shebang bleibt die erste Zeile. Für
JSON oder binäre Assets eine gleichnamige `.license`-Datei verwenden.

Drittmaterial nur mit kompatiblen Bedingungen übernehmen, ursprüngliche
Lizenz- und Copyright-Hinweise erhalten und `THIRD_PARTY_NOTICES.md` ergänzen.
Neue Ausnahmen im Lizenzprüfskript müssen eng auf das übernommene Material
begrenzt sein. Drittmaterial nicht pauschal als eigenen AGPL-Code kennzeichnen.
