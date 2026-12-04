#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
set -eu
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  umask 077
  python3 -c 'import secrets; from pathlib import Path; Path(".env").write_text("POSTGRES_PASSWORD=" + secrets.token_hex(24) + "\nSECRET_KEY=" + secrets.token_hex(32) + "\n")'
fi
python3 - <<'PY'
import base64
import secrets
from pathlib import Path
path = Path('.env')
content = path.read_text()
if not any(line.startswith('M365_TOKEN_KEY=') and line.split('=', 1)[1].strip() for line in content.splitlines()):
    content = '\n'.join(line for line in content.splitlines() if not line.startswith('M365_TOKEN_KEY='))
    path.write_text(content + '\nM365_TOKEN_KEY=' + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode() + '\n')
path.chmod(0o600)
PY
sh scripts/create_local_certificate.sh
mkdir -p data branding
# Container processes run as UID 1000; preserve access for the host user too.
if [ "$(uname -s)" = Linux ]; then
  docker compose run --rm --no-deps --user root --entrypoint chown web -R 1000:1000 /data
fi
docker compose up --build -d
printf '\nAnwendung gestartet. Standardadresse: https://audio.test\n'
printf 'Domain und Port sind über APP_DOMAIN und PORT in .env konfigurierbar.\n'
printf 'Die Domain muss lokal aufgelöst werden und tls/<APP_DOMAIN>.crt muss vertrauenswürdig sein. Anleitung: docs/installation.md\n'
printf 'Beim ersten Start lädt der Worker das Sprachmodell. Status: docker compose logs -f worker\n'
printf 'Entra-Ersteinrichtung: docker compose exec web python -m app.manage configure-entra\n'
printf 'Entra-Anleitung: docs/entra.md; Einrichtung unter <eigene Adresse>/auth/setup\n'
