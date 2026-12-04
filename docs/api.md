<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# REST-API und Webhooks

Die Domain `audio.example.com` in den Beispielen durch die eigene Domain ersetzen.

Die interaktive **Swagger-UI-Dokumentation** ist unter
[`/api`](https://audio.example.com/api) verfügbar, die OpenAPI-3.1-Datei unter
[`/api/openapi.json`](https://audio.example.com/api/openapi.json).
Beide sind ohne Anmeldung lesbar. Die eigentlichen API-Endpunkte bleiben mit
persönlichen Bearer-Tokens geschützt. Die Dokumentation umfasst Uploads, Downloads,
Statusabfragen sowie Webhook-Payload, HMAC-Signaturprüfung und Wiederholungen.

Zum Testen in der Dokumentation **Authorize** wählen und nur den Token einfügen
(ohne `Bearer`). Danach einen Endpunkt öffnen, **Try it out** und **Execute** wählen.
Ein Upload legt dabei einen echten Auftrag an. Tokens werden nur im Seitenspeicher
gehalten und beim Neuladen verworfen. JavaScript und CSS werden lokal ausgeliefert;
es gibt keine CDN-Abhängigkeit oder externe Online-Validierung. Die Domain-CSP bleibt
unverändert. Die fest eingebundene Version von `swagger-ui-dist` steht mit Quelle,
Paket-Prüfsumme und Lizenzen unter `app/static/vendor/swagger-ui/`.

Nach der Entra-Anmeldung unter **API-Zugang** einen persönlichen Token erstellen.
Der Token wird nur einmal angezeigt; PostgreSQL speichert ausschliesslich dessen
SHA-256-Hash. Standardgültigkeit: 90 Tage, wählbar zwischen 1 und 365 Tagen, maximal
20 gleichzeitig aktive Tokens. Alle API-Zugriffe prüfen den Besitzer und seine lokale
Freigabe. Ein gesperrter Benutzer, widerrufener oder abgelaufener Token erhält HTTP 401.
Eine Änderung der Entra-Mandanten-/Client-ID widerruft vorhandene API-Tokens.
Die Tokens sind eigene Anwendungszugänge und keine Microsoft-Graph-Tokens.
Ihre Gültigkeit ist unabhängig von der Browser-Sitzung. Entra-Rollenänderungen werden
nicht bei jedem API-Aufruf online abgefragt; für eine sofortige Sperre API-Tokens
widerrufen oder den Benutzer lokal unter Administration sperren.

Basisadresse: `https://audio.example.com/api/v1`. Authentifizierung ausschliesslich
über `Authorization: Bearer <TOKEN>`; Browser-Cookies reichen dafür nicht aus. Die
browserbasierte Token-Verwaltung bleibt durch Entra-Anmeldung und CSRF geschützt.
In den Beispielen enthält `AUDIO_API_TOKEN` deinen zuvor gespeicherten Token.

| Methode | Pfad | Funktion |
|---|---|---|
| GET | `/me` | Besitzer und Rolle des Tokens |
| POST | `/jobs` | Multipart-Audio-Upload; Antwort 202 mit Auftrags-ID und Status-URL |
| GET | `/jobs?page=1` | Eigene Aufträge, 20 pro Seite |
| GET | `/jobs/<id>` | Transkriptions- und Webhook-Status |
| GET | `/jobs/<id>/transcript?format=txt` | TXT oder HTML aus PostgreSQL herunterladen |
| GET | `/jobs/<id>/audio` | Originalaufnahme herunterladen |
| GET | `/openapi.json` | OpenAPI 3.1 für Postman oder Client-Generatoren |

Uploads verwenden dieselbe Audio-/FFprobe-Validierung und Grössenbegrenzung wie das
UI. Ohne `language` gilt `auto`, ohne `speakers` gilt `none`. API-Aufträge sind auch in
deinem persönlichen UI sichtbar. Fremde IDs liefern HTTP 404, auch für Administratoren.
Ein noch nicht fertiges Transkript liefert HTTP 409. Ohne `Idempotency-Key` legt ein erfolgreicher POST einen neuen Auftrag an.
Für sichere Wiederholungen denselben Header und identische Eingaben verwenden;
geänderte Eingaben mit demselben Schlüssel liefern einen Konflikt.

```sh
curl --fail-with-body \
  -H "Authorization: Bearer $AUDIO_API_TOKEN" \
  -F 'audio=@/pfad/aufnahme.m4a' \
  -F 'language=de' -F 'speakers=none' \
  -F 'webhook_url=https://dein-empfaenger.example/transcription' \
  https://audio.example.com/api/v1/jobs

curl --fail-with-body -H "Authorization: Bearer $AUDIO_API_TOKEN" \
  https://audio.example.com/api/v1/jobs/AUFTRAGS_ID

curl --fail-with-body -H "Authorization: Bearer $AUDIO_API_TOKEN" \
  'https://audio.example.com/api/v1/jobs/AUFTRAGS_ID/transcript?format=txt' \
  -o transcript.txt
```

`webhook_url` ist optional. Wenn angegeben, enthält die Upload-Antwort einmalig
`webhook_signing_secret`. Alternativ einen eigenen Schlüssel von 32–256 druckbaren
Zeichen ohne Leerzeichen als `webhook_secret` mitsenden. URL und Signaturschlüssel
werden mit `M365_TOKEN_KEY` verschlüsselt gespeichert und in späteren Statusantworten
nicht ausgegeben. Der Bearer-Token wird niemals an den Webhook-Empfänger übertragen.

Nach Erfolg oder Fehler sendet der separate `notifier`-Dienst einen JSON-POST:

```json
{
  "id": "EVENT_UUID",
  "type": "transcription.completed",
  "created_at": "2026-10-07T12:00:00+00:00",
  "job": {
    "id": "AUFTRAGS_UUID",
    "status": "completed",
    "attempt": 1,
    "status_url": "https://audio.example.com/api/v1/jobs/AUFTRAGS_UUID",
    "transcript_url": "https://audio.example.com/api/v1/jobs/AUFTRAGS_UUID/transcript?format=txt"
  }
}
```

Bei Fehlern lautet der Typ `transcription.failed` und `transcript_url` ist `null`.
Auch ein abgelaufener Worker-Auftrag erzeugt eine Fehlermeldung. Die Nachricht
enthält keine Audiodaten und keinen Transkripttext; das Ergebnis wird authentifiziert
über die API abgerufen. Der Auftrag speichert die beim Upload gültige Basisadresse.

Signaturheader: `X-Audio-Event-Id`, `X-Audio-Timestamp` (Unix-Sekunden) und
`X-Audio-Signature: sha256=<HEX>`. Der Empfänger berechnet HMAC-SHA256 über
`timestamp + "." + unveränderte UTF-8-Request-Bytes` mit dem Webhook-Schlüssel.
Vor Verarbeitung Signatur und ein Zeitfenster von beispielsweise fünf Minuten prüfen:

```python
import hashlib
import hmac
import time

def verify_webhook(secret, headers, raw_body):
    timestamp = headers.get("X-Audio-Timestamp", "")
    try:
        if abs(time.time() - int(timestamp)) > 300:
            return False
    except ValueError:
        return False
    digest = hmac.new(secret.encode(), timestamp.encode() + b"." + raw_body,
                      hashlib.sha256).hexdigest()
    return hmac.compare_digest(headers.get("X-Audio-Signature", ""), "sha256=" + digest)
```

Der Empfänger bestätigt mit HTTP 2xx. Andere Statuscodes, Timeouts und Verbindungsfehler
werden bis zu sechs Mal zugestellt, mit Pausen von 30 Sekunden, 2 Minuten, 10 Minuten,
30 Minuten und 2 Stunden. Weiterleitungen werden nicht verfolgt. Eine Event-ID und
deren Payload bleiben bei Wiederholungen identisch; Timestamp und Signatur sind frisch.
Zustellung erfolgt **mindestens einmal**: nach einer erfolgreichen HTTP-Zustellung
kann ein Prozessabbruch vor dem Datenbankcommit eine Wiederholung verursachen. Bereits
verarbeitete Event-IDs dauerhaft merken und erneut mit 2xx bestätigen.
Für die Deduplizierung die `id` aus dem signierten JSON verwenden und mit
`X-Audio-Event-Id` abgleichen. Eine erneute
Transkription im UI erzeugt eine neue Event-ID mit höherer `job.attempt`.

Die Outbox wird in derselben Datenbanktransaktion wie der fertige Auftrag gespeichert;
Neustarts erhalten ausstehende Zustellungen. Parallele Notifier verwenden
`FOR UPDATE SKIP LOCKED`. Der Webhook-Status ist unter `job.webhook.status` abrufbar:
`waiting`, `pending`, `delivered`, `failed` oder `cancelled`, mit Zustellversuchszähler
und Event-ID. Gesperrte Besitzer erhalten keine weitere Webhook-Zustellung. Eine
fehlgeschlagene Benachrichtigung ändert den erfolgreichen Transkriptionsstatus nicht.

Standardmässig sind nur HTTPS-Ziele mit gültigem Zertifikat und öffentlich auflösbaren
IP-Adressen erlaubt. Jede Zustellung prüft die DNS-Adressen erneut und verbindet sich
direkt mit einer geprüften IP, unter Beibehaltung von Hostname und TLS-SNI. Details:
[urllib3 Custom SNI](https://urllib3.readthedocs.io/en/stable/advanced-usage.html#custom-sni-hostname).
Private Ziele können Betreiber über exakte Hostnamen in `WEBHOOK_ALLOWED_HOSTS`
freigeben; Wildcards sind nicht vorgesehen. Für eine private CA ein CA-Bundle
schreibgeschützt in den Notifier mounten und dessen Container-Pfad als
`WEBHOOK_CA_BUNDLE` setzen. TLS-Prüfung bleibt aktiv.
