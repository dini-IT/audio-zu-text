# SPDX-License-Identifier: AGPL-3.0-only
"""Small Microsoft Graph client with bounded retries and safe streamed downloads."""
import hashlib
import re
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests

from .m365_auth import M365Error
from .storage import ALLOWED_EXTENSIONS

GRAPH = "https://graph.microsoft.com/v1.0"


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.,!\-]{1,512}", value) or ".." in value:
        raise M365Error("Ungültige Microsoft-Datei- oder Ordnerkennung.")
    return quote(value, safe="")


def graph_url(path):
    url = path if path.startswith("https://") else GRAPH + path
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "graph.microsoft.com" or not parts.path.startswith("/v1.0/"):
        raise M365Error("Ungültige Microsoft-Graph-Adresse.")
    return url


def safe_cloud_url(url):
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https" and not parts.username and not parts.password
                and parts.port in (None, 443) and any(
                    parts.hostname and parts.hostname.endswith("." + domain)
                    for domain in ("sharepoint.com", "1drv.com", "sharepointonline.com")))
    except ValueError:
        return False


def audio_metadata(item, limit):
    name = item.get("name", "")
    if not isinstance(name, str) or "/" in name or "\\" in name:
        raise M365Error("Die Microsoft-Datei hat einen ungültigen Namen.")
    extension = Path(name).suffix.lower()
    if "file" not in item or "folder" in item or extension not in ALLOWED_EXTENSIONS:
        raise M365Error("Bitte wähle eine unterstützte Audiodatei aus.")
    size = item.get("size", 0)
    if not isinstance(size, int) or size <= 0 or size > limit:
        raise M365Error("Die Datei ist leer oder überschreitet das konfigurierte Grössenlimit.")
    if not item.get("eTag"):
        raise M365Error("Die Dateiversion konnte nicht ermittelt werden. Bitte lade die Liste neu.")
    return name, extension, size


class GraphClient:
    def __init__(self, token, http=None):
        self.token = token
        self.http = http or requests.Session()

    def close(self):
        self.http.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def request(self, path, stream=False):
        url = graph_url(path)
        for attempt in range(3):
            try:
                response = self.http.get(url, headers={"Authorization": "Bearer " + self.token},
                                         timeout=(5, 30), allow_redirects=False, stream=stream)
            except requests.RequestException:
                raise M365Error("Microsoft 365 ist nicht erreichbar. Bitte versuche es später erneut.", 503) from None
            if response.status_code in (429, 503) and attempt < 2:
                delay = response.headers.get("Retry-After", str(2 ** attempt))
                response.close()
                if not delay.isdigit() or int(delay) > 10:
                    raise M365Error("Microsoft begrenzt gerade die Anfragen. Bitte versuche es später erneut.", 429)
                time.sleep(max(1, int(delay)))
                continue
            if response.status_code in (200, 302):
                return response
            status = response.status_code
            response.close()
            messages = {
                401: "Deine Microsoft-Anmeldung ist abgelaufen. Bitte verbinde dein Konto erneut.",
                403: "Du hast keinen Zugriff auf diese Datei oder die Leseberechtigung wurde nicht freigegeben.",
                404: "Die Datei oder der Ordner wurde nicht gefunden. Möglicherweise wurde er verschoben oder gelöscht.",
                429: "Microsoft begrenzt gerade die Anfragen. Bitte versuche es später erneut.",
            }
            raise M365Error(messages.get(status, "Microsoft konnte die Anfrage nicht verarbeiten. Bitte versuche es später erneut."),
                            status if status in messages else 502)

    def get(self, path):
        with self.request(path) as response:
            if response.status_code != 200:
                raise M365Error("Unerwartete Weiterleitung bei Microsoft Graph.", 502)
            try:
                result = response.json()
                if not isinstance(result, dict):
                    raise ValueError()
                return result
            except ValueError:
                raise M365Error("Microsoft lieferte eine unlesbare Antwort.", 502) from None

    def item(self, drive_id, item_id):
        return self.get(f"/drives/{identifier(drive_id)}/items/{identifier(item_id)}")

    def download(self, drive_id, item_id, destination, limit, expected_size, tick, stop_event):
        response = self.request(f"/drives/{identifier(drive_id)}/items/{identifier(item_id)}/content", stream=True)
        try:
            for _ in range(4):
                if response.status_code not in (301, 302, 303, 307, 308):
                    break
                url = response.headers.get("Location", "")
                response.close()
                if not safe_cloud_url(url):
                    raise M365Error("Microsoft lieferte eine nicht unterstützte Downloadadresse.", 502)
                # No Graph bearer token on a preauthenticated storage URL.
                response = self.http.get(url, headers={}, stream=True, allow_redirects=False, timeout=(5, 30))
            if response.status_code != 200:
                raise M365Error("Die Datei konnte nicht heruntergeladen werden. Bitte starte den Auftrag erneut.", 502)
            content_length = response.headers.get("Content-Length")
            if content_length and content_length.isdigit() and int(content_length) > limit:
                raise M365Error("Die Datei überschreitet das konfigurierte Grössenlimit.")
            size, last_tick = 0, 0.0
            digest = hashlib.sha256()
            with Path(destination).open("wb") as file:
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if stop_event.is_set():
                        raise M365Error("Der Download wurde unterbrochen. Du kannst den Auftrag erneut starten.")
                    if time.monotonic() - last_tick >= 3:
                        tick()
                        last_tick = time.monotonic()
                    size += len(chunk)
                    if size > limit:
                        raise M365Error("Die Datei überschreitet das konfigurierte Grössenlimit.")
                    digest.update(chunk)
                    file.write(chunk)
            if size != expected_size:
                raise M365Error("Der Download ist unvollständig oder die Datei wurde geändert. Bitte wähle sie erneut aus.")
            return digest.hexdigest()
        except requests.RequestException:
            raise M365Error("Der Download wurde durch einen Netzwerkfehler unterbrochen. Bitte starte den Auftrag erneut.", 503) from None
        finally:
            response.close()
