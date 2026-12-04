#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Print file metadata, or upload using a file-bound MCP grant supplied on stdin."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

import requests


def validated_upload_url(value, server):
    """Bind the untrusted grant to the HTTPS origin explicitly chosen by the user."""
    if not server:
        raise ValueError('--server ist beim Upload erforderlich.')
    origin, target = urlsplit(server), urlsplit(value)
    if (origin.scheme != 'https' or not origin.hostname or origin.username or origin.password
            or origin.path not in ('', '/') or origin.query or origin.fragment
            or origin.port == 0):
        raise ValueError('--server muss eine HTTPS-Origin ohne Pfad oder Zugangsdaten sein.')
    if (target.scheme != 'https' or target.hostname != origin.hostname
            or (target.port or 443) != (origin.port or 443)
            or target.path != '/mcp-audio-upload' or target.username or target.password
            or target.query or target.fragment or target.port == 0):
        raise ValueError('Unerwartetes Uploadziel; kein Upload ausgeführt.')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--upload', action='store_true', help='Read prepare_audio_upload result JSON from stdin')
    parser.add_argument('--server', help='Expected HTTPS origin, required for --upload (e.g. https://audio.example.com)')
    args = parser.parse_args()
    with args.file.open('rb') as audio:
        digest = hashlib.file_digest(audio, 'sha256').hexdigest()
        size = audio.tell()
        if not args.upload:
            print(json.dumps(dict(filename=args.file.name, size_bytes=size, sha256=digest)))
            return
        grant = json.load(sys.stdin)
        upload_url = validated_upload_url(grant['upload_url'], args.server)
        audio.seek(0)
        response = requests.post(upload_url, data=audio,
            headers={'Content-Type': 'application/octet-stream',
                     'X-Audio-Upload-Token': grant['upload_token']},
            timeout=(15, 180), allow_redirects=False)
        if response.status_code != 202:
            # Do not print request headers, upload grants or untrusted error pages.
            raise RuntimeError(f'Upload fehlgeschlagen (HTTP {response.status_code}).')
        print(json.dumps(response.json(), ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, requests.RequestException) as exc:
        print(f'Upload nicht abgeschlossen: {type(exc).__name__}', file=sys.stderr)
        sys.exit(1)
