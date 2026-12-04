#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
set -eu
cd "$(dirname "$0")/.."
umask 077
openssl_bin=${OPENSSL_BIN:-openssl}
if [ -z "${OPENSSL_BIN:-}" ]; then
  for candidate in /opt/homebrew/bin/openssl /usr/local/opt/openssl@3/bin/openssl; do
    if [ -x "$candidate" ]; then openssl_bin=$candidate; break; fi
  done
fi
mkdir -p tls
chmod 700 tls
domain=$(python3 - <<'PY'
import os, re
from pathlib import Path
values = {}
if Path('.env').is_file():
    for line in Path('.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
domain = os.environ.get('APP_DOMAIN', values.get('APP_DOMAIN', 'audio.test'))
if len(domain) > 253 or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in domain.split('.')):
    raise SystemExit('APP_DOMAIN muss ein gültiger DNS-Name ohne Protokoll, Port oder Pfad sein.')
print(domain)
PY
)
certificate="tls/$domain.crt"
private_key="tls/$domain.key"

if [ "${1:-}" != "--renew" ] && [ -f "$certificate" ] && [ -f "$private_key" ]; then
  if ! "$openssl_bin" x509 -checkend 604800 -noout -in "$certificate" >/dev/null; then
    printf 'Das lokale Zertifikat läuft bald ab. Bitte scripts/create_local_certificate.sh --renew ausführen und erneut vertrauen.\n' >&2
  fi
  exit 0
fi

# Generate into temporary files so failed renewal keeps the working pair intact.
temporary=$(mktemp -d tls/.certificate-XXXXXX)
trap 'rm -rf "$temporary"' EXIT HUP INT TERM
cat > "$temporary/openssl.cnf" <<CONFIG
[req]
distinguished_name = subject
x509_extensions = server
prompt = no
[subject]
CN = Audio-zu-Text
O = Audio-zu-Text Local Development
[server]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = DNS:$domain,DNS:localhost,IP:127.0.0.1,IP:::1
subjectKeyIdentifier = hash
CONFIG
"$openssl_bin" req -x509 -newkey rsa:2048 -sha256 -nodes -days 365 \
  -config "$temporary/openssl.cnf" \
  -keyout "$temporary/localhost.key" -out "$temporary/localhost.crt" 2> "$temporary/generation.log" || {
    cat "$temporary/generation.log" >&2
    exit 1
  }
"$openssl_bin" verify -CAfile "$temporary/localhost.crt" -purpose sslserver "$temporary/localhost.crt"
mv "$temporary/localhost.key" "$private_key"
mv "$temporary/localhost.crt" "$certificate"
chmod 600 "$private_key"
chmod 644 "$certificate"
printf 'Lokales HTTPS-Zertifikat erstellt: %s\n' "$certificate"
"$openssl_bin" x509 -in "$certificate" -noout -dates -fingerprint -sha256
