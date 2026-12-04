# SPDX-License-Identifier: AGPL-3.0-only
"""Real local speech -> upload -> PostgreSQL -> noScribe -> download.

Run on the host with FFmpeg installed. Creates clearly named test recordings in the UI.
No external audio, user data, microphone, or external transcription service.
"""
import hashlib
import http.cookiejar
import json
import os
import re
import ssl
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path


BASE = os.environ.get("SMOKE_BASE_URL", "https://audio.test").rstrip("/")


def main():
    tls = ssl.create_default_context(cafile=os.environ.get("SMOKE_CA_FILE", "tls/audio.test.crt"))
    cookie_file = os.environ.get('SMOKE_COOKIE_FILE')
    if not cookie_file:
        raise SystemExit('Seit Version 0.3 ist eine Entra-Anmeldung erforderlich. SMOKE_COOKIE_FILE auf eine lokale Netscape-Cookie-Datei einer eigenen aktiven Sitzung setzen; keine Sitzung wird automatisch erzeugt.')
    cookies = http.cookiejar.MozillaCookieJar(cookie_file)
    cookies.load(ignore_discard=True)
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies),
                                        urllib.request.HTTPSHandler(context=tls))
    opener.addheaders = [("Referer", BASE + "/")]
    with opener.open(BASE) as response:
        if '/auth/' in response.url:
            raise SystemExit('Die Entra-Sitzung ist abgelaufen. Bitte erneut anmelden und die Cookie-Datei aktualisieren.')
        html = response.read().decode()
    token = re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)
    speech = "Hello and welcome. This is a test of our local transcription application. The recording is stored on this computer. We use the application to turn speech into text. Thank you for listening."
    jobs = []
    retry_ids = [value for value in os.environ.get("SMOKE_RETRY_IDS", "").split(",") if value]
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        wav = root / "speech.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"flite=text='{speech}':voice=slt", str(wav)], check=True)
        cases = [("wav", "none", None), ("m4a", "none", "aac"), ("opus", "auto", "libopus")]
        for case_index, (extension, speakers, codec) in enumerate(cases):
            audio = root / ("speech." + extension)
            if codec:
                subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), "-c:a", codec, str(audio)], check=True)
            boundary = "noscribe-smoke-boundary"
            fields = {"csrf_token": token, "language": "en", "speakers": speakers}
            parts = []
            for name, value in fields.items():
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="Funktionstest.{extension}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode())
            parts += [audio.read_bytes(), f"\r\n--{boundary}--\r\n".encode()]
            if retry_ids:
                job_id = retry_ids[case_index]
                original = opener.open(BASE + f"/jobs/{job_id}/files/audio").read()
                request = urllib.request.Request(BASE + f"/jobs/{job_id}/retry", data=b"",
                                                 headers={"X-CSRFToken": token})
                opener.open(request, timeout=60).close()
            else:
                request = urllib.request.Request(BASE + "/jobs", data=b"".join(parts), headers={
                    "Content-Type": "multipart/form-data; boundary=" + boundary, "Accept": "application/json"})
                result = json.load(opener.open(request, timeout=60))
                job_id = result["url"].rsplit("/", 1)[-1]
                original = audio.read_bytes()
            jobs.append((job_id, hashlib.sha256(original).hexdigest(), extension))
            print(f"Uploaded {extension}: {job_id}", flush=True)
        deadline = time.monotonic() + int(os.environ.get("SMOKE_TIMEOUT", "900"))
        pending = list(jobs)
        last_status = {}
        while pending:
            if time.monotonic() > deadline:
                raise RuntimeError("Timed out waiting for real noScribe transcription")
            for job_id, digest, extension in list(pending):
                job = json.load(opener.open(BASE + "/api/jobs/" + job_id))["job"]
                if last_status.get(job_id) != job["status"]:
                    print(f"{extension}: {job['status']}", flush=True)
                    last_status[job_id] = job["status"]
                if job["status"] == "failed":
                    log = opener.open(BASE + f"/jobs/{job_id}/files/log").read().decode()
                    raise RuntimeError(f"{extension} failed: {job['error']}\n{log[-7000:]}")
                if job["status"] == "completed":
                    prefix = BASE + f"/jobs/{job_id}/files/"
                    text = opener.open(prefix + "txt").read().decode()
                    assert "hello" in text.lower() and "computer" in text.lower(), text
                    assert hashlib.sha256(opener.open(prefix + "audio").read()).hexdigest() == digest
                    assert opener.open(prefix + "html").headers["Content-Disposition"].startswith("attachment;")
                    assert opener.open(BASE + "/jobs/" + job_id).status == 200
                    print(f"PASS {extension}: original unchanged, speech recognized, TXT + HTML downloadable", flush=True)
                    pending.remove((job_id, digest, extension))
            if pending:
                time.sleep(5)
        print("PASS: real noScribe end-to-end test for WAV, M4A and OPUS (with speaker detection).", flush=True)


if __name__ == "__main__":
    main()
