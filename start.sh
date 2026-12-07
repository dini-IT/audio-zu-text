#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
set -eu
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  umask 077
  mode=${AUTH_MODE:-}
  if [ -z "$mode" ] && [ -t 0 ]; then
    printf 'Anmeldeart wählen (m365/local) [m365]: '
    read -r mode
  fi
  mode=${mode:-m365}
  case "$mode" in m365|local) ;; *) printf 'AUTH_MODE muss m365 oder local sein.\n' >&2; exit 1 ;; esac
  python3 -c 'import secrets; from pathlib import Path; Path(".env").write_text("POSTGRES_PASSWORD=" + secrets.token_hex(24) + "\nSECRET_KEY=" + secrets.token_hex(32) + "\n")'
  printf 'AUTH_MODE=%s\n' "$mode" >> .env
  if [ "$mode" = local ]; then
    printf 'LOCAL_BOOTSTRAP_USER=%s:%s\n' "$(id -u)" "$(id -g)" >> .env
    if [ -z "${LOCAL_ADMIN_INITIAL_PASSWORD_FILE:-}" ]; then
      python3 - <<'LOCAL'
import os, secrets
from pathlib import Path
p = Path(os.environ.get("LOCAL_BOOTSTRAP_DIR", "private/bootstrap")) / "admin-initial-password"
p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
if not p.exists():
    with p.open('x') as stream:
        stream.write(secrets.token_urlsafe(24) + '\n')
print(f'Initialpasswort in {p} (48 Stunden gültig).')
LOCAL
    fi
  fi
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
if [ "${AUTH_MODE:-$(sed -n 's/^AUTH_MODE=//p' .env)}" = local ]; then
  printf 'Lokale Anmeldung: /auth/login. Nach dem Passwortwechsel den Authenticator einrichten und die Codes sichern.\n'
else
  printf 'Entra-Ersteinrichtung: docker compose exec web python -m app.manage configure-entra\n'
fi
