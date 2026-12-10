#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""First installation and repeatable startup with release images."""
import argparse
import base64
import errno
import ipaddress
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def ask(label, default, choices=None):
    while True:
        value = input(f"{label} [{default}]: ").strip() or default
        if not choices or value in choices:
            return value
        print("Bitte wählen: " + ", ".join(choices))


def endpoint_port(address, value, label, interactive, other=None):
    while True:
        port = 0
        try:
            port = int(value)
            if port == other or not 1 <= port <= 65535:
                raise ValueError
            with socket.socket() as probe:
                try:
                    probe.bind((address, port))
                except PermissionError:
                    # Docker can publish privileged ports even when the invoking
                    # user cannot bind them. Check the interface and TCP listener.
                    if port >= 1024:
                        raise
                    probe.bind((address, 0))
                    probe.settimeout(1)
                    if probe.connect_ex((address, port)) != errno.ECONNREFUSED:
                        raise ValueError
            return port
        except (OSError, ValueError):
            if not interactive:
                raise ValueError(f"{label} {value} auf {address} ist nicht verfügbar. Anderen Port angeben.")
            print(f"{label} {value} auf {address} ist nicht verfügbar.")
            value = ask(label, str(port + 1 if 0 < port < 65535 else 8443))


def new_profile(args, interactive):
    env = os.environ
    suggested = "server" if env.get("BIND_ADDRESS", "127.0.0.1") != "127.0.0.1" else "rechner"
    target = args.target or (ask("Installationsort (rechner/server)", suggested, {"rechner", "server"}) if interactive else suggested)
    server = target == "server"
    domain = args.domain or env.get("APP_DOMAIN") or (ask("Interner DNS-Name", "audio.home.arpa") if server and interactive else "")
    if not domain and not server:
        domain = "localhost"
    if (not domain or len(domain) > 253 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in domain.split(".")) or (server and ("." not in domain or domain.endswith(".localhost")))):
        raise ValueError("Einen gültigen DNS-Namen angeben (Server: --domain audio.home.arpa).")
    address = args.bind or env.get("BIND_ADDRESS") or (ask("LAN-IPv4 des Servers", "") if server and interactive else "")
    if not address and not server:
        address = "127.0.0.1"
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError as exc:
        raise ValueError("Die IPv4-Adresse der vorgesehenen Schnittstelle mit --bind angeben.") from exc
    if ip.is_unspecified or ip.is_multicast or server == ip.is_loopback:
        raise ValueError("Für 'rechner' eine Loopback-Adresse und für 'server' die konkrete LAN-IP verwenden.")
    mode = args.auth or env.get("AUTH_MODE") or (ask("Anmeldung (local/m365)", "local", {"local","m365"}) if interactive else "local")
    if mode not in {"local", "m365"}:
        raise ValueError("AUTH_MODE muss local oder m365 sein.")
    def port_value(key, option, default):
        return option if option is not None else env.get(key, default)
    port = endpoint_port(address, port_value("PORT", args.port, 443 if server else 8443), "HTTPS-Port", interactive)
    http = endpoint_port(address, port_value("HTTP_PORT", args.http_port, 80 if server else 8080), "HTTP-Port", interactive, port)
    profile = dict(APP_DOMAIN=domain, BIND_ADDRESS=address, PORT=port, HTTP_PORT=http, AUTH_MODE=mode,
                   POSTGRES_PASSWORD=secrets.token_hex(24), SECRET_KEY=secrets.token_hex(32),
                   M365_TOKEN_KEY=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
    if mode == "local":
        profile["LOCAL_BOOTSTRAP_USER"] = f"{os.getuid()}:{os.getgid()}"
    for key in ("IMAGE_PREFIX", "IMAGE_TAG", "COMPOSE_PROJECT_NAME"):
        if env.get(key):
            if not re.fullmatch(r"[a-zA-Z0-9_./:-]+", env[key]):
                raise ValueError(f"Ungültiger Wert für {key}.")
            profile[key] = env[key]
    return profile


def create_profile(settings):
    # Publish only a complete profile; never overwrite keys from another start.
    with tempfile.NamedTemporaryFile("w", dir=".", prefix=".start-", delete=False) as tmp:
        path = Path(tmp.name)
        try:
            for key, value in settings.items():
                tmp.write(f"{key}={value}\n")
            tmp.flush()
            os.link(path, ".env")
        finally:
            path.unlink(missing_ok=True)


def prepare_bootstrap(service):
    env = service["environment"]
    if env["AUTH_MODE"] != "local":
        return
    mount = next(v for v in service["volumes"] if v["target"] == "/run/audio-bootstrap")
    path = Path(mount["source"]) / "admin-initial-password"
    if env["LOCAL_ADMIN_INITIAL_PASSWORD_FILE"] != "/run/audio-bootstrap/admin-initial-password":
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with path.open("x") as output:
            output.write(secrets.token_urlsafe(24) + "\n")
    except FileExistsError:
        pass


def wait_for_login(domain, authority, endpoint, *, timeout=90):
    # Preserve the browser's Host and TLS server name before LAN DNS is configured.
    address, port = endpoint
    if ":" in address:
        address = f"[{address}]"
    command = ["curl", "--disable", "--silent", "--show-error", "--noproxy", "*",
               "--connect-to", f"{domain}::{address}:{port}", "--cacert", f"tls/{domain}.crt",
               "--max-filesize", "262144", "--write-out", r"\n%{http_code} %{content_type}",
               f"https://{authority}/auth/login"]
    deadline = time.monotonic() + timeout
    problem = "keine Antwort"
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            result = subprocess.run(command, capture_output=True, timeout=min(3, remaining))
        except subprocess.TimeoutExpired:
            problem = "Zeitüberschreitung beim HTTPS-Abruf"
        else:
            body, _, status = result.stdout.rpartition(b"\n")
            if result.returncode:
                problem = result.stderr.decode(errors="replace").strip() or f"curl-Fehler {result.returncode}"
            elif status.split(b";", 1)[0].strip().lower() != b"200 text/html":
                problem = "HTTP " + status.decode(errors="replace")
            elif (b'<meta name="csrf-token"' in body and body.rstrip().endswith(b"</html>")
                  and (b'name="csrf_token"' in body or b'href="/auth/setup"' in body)):
                return
            else:
                problem = "unvollständige oder unerwartete Anmeldeseite"
        time.sleep(min(1, max(0, deadline - time.monotonic())))
    raise ValueError(f"HTTPS-Anmeldeseite nach {timeout} Sekunden nicht bereit ({problem}). "
                     "Mit docker compose logs --tail=50 caddy web prüfen und ./start.sh erneut ausführen.")


def start(args):
    if not shutil.which("openssl"):
        raise ValueError("OpenSSL fehlt. Bitte zuerst OpenSSL installieren.")
    if not shutil.which("curl"):
        raise ValueError("curl fehlt. Bitte zuerst curl für die HTTPS-Prüfung installieren.")
    memory = int(subprocess.check_output(["docker", "info", "--format", "{{.MemTotal}}"], text=True))
    if memory < 8_000_000_000:
        print("Docker stehen weniger als 8 GB RAM zur Verfügung. Die Modellverarbeitung kann fehlschlagen.", flush=True)
    subprocess.run(["docker", "compose", "version"], check=True)
    if shutil.disk_usage(".").free < 5 * 1024**3:
        print("Weniger als 5 GiB freier Speicher im Installationsverzeichnis. Speicher für Modelle und Aufnahmen prüfen.", flush=True)
    first = not Path(".env").exists()
    if first:
        project = os.environ.get("COMPOSE_PROJECT_NAME", "noscribe-web")
        projects = json.loads(subprocess.check_output(["docker", "compose", "ls", "--all", "--format", "json"]))
        for existing in projects:
            files = existing.get("ConfigFiles", "").split(",")
            if existing["Name"] == project and not any(Path(f).resolve().parent == Path.cwd() for f in files):
                raise ValueError(f"Compose-Projekt {project} gehört zu einer anderen Installation. Ein eigenes COMPOSE_PROJECT_NAME angeben.")
        create_profile(new_profile(args, sys.stdin.isatty()))
    elif any(value is not None for value in (args.target, args.auth, args.domain, args.bind, args.port, args.http_port)):
        raise ValueError("Diese Installation hat bereits eine .env. Zum erneuten Start ./start.sh ohne Einrichtungsoptionen ausführen.")
    # Older installations may predate the separate encryption key.
    content = Path(".env").read_text()
    if not re.search(r"^M365_TOKEN_KEY=.+$", content, re.MULTILINE):
        with Path(".env").open("a") as out:
            out.write("\nM365_TOKEN_KEY=" + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode() + "\n")
    compose = ["docker", "compose"]
    if args.source_build:
        compose.extend(["-f", "compose.yaml", "-f", "compose.build.yaml"])
        for filename in ("compose.override.yml", "compose.override.yaml"):
            if Path(filename).exists():
                compose.extend(["-f", filename])
    config = json.loads(subprocess.check_output([*compose, "config", "--format", "json"]))
    services = config["services"]
    env = services["web"]["environment"]
    # Only initialize the first-login secret for a new installation or an interrupted first start.
    if first or (not Path(".homelab-ready").exists() and not subprocess.check_output([*compose, "ps", "--all", "-q", "migrate"]).strip()):
        prepare_bootstrap(services["migrate"])
    subprocess.run(["sh", "scripts/create_local_certificate.sh"], check=True, env=dict(os.environ, APP_DOMAIN=env["APP_DOMAIN"]))
    for mount in services["web"]["volumes"]:
        if mount["type"] == "bind" and mount["target"] in {"/data", "/branding"}:
            Path(mount["source"]).mkdir(parents=True, exist_ok=True)
    if args.source_build:
        subprocess.run([*compose, "build", "web", "mcp", "worker"], check=True)
    else:
        subprocess.run([*compose, "pull", "--policy", "missing"], check=True)
    if platform.system() == "Linux":
        subprocess.run([*compose, "run", "--rm", "--no-deps", "--user", "root",
                        "--entrypoint", "chown", "web", "-R", "1000:1000", "/data"], check=True)
    subprocess.run([*compose, "up", "-d", "--no-build"], check=True)
    domain = env["APP_DOMAIN"]
    port = str(env["PORT"])
    authority = domain if port == "443" else f"{domain}:{port}"
    url = f"https://{authority}"
    https_port = next((p for p in services["caddy"].get("ports", [])
                       if p["target"] == 443 and p.get("protocol", "tcp") == "tcp"), None)
    if not https_port or not https_port.get("published"):
        raise ValueError("Für den HTTPS-Port von Caddy fehlt ein veröffentlichter Host-Port.")
    bind = ipaddress.ip_address(https_port.get("host_ip") or "0.0.0.0")
    address = ("::1" if bind.version == 6 else "127.0.0.1") if bind.is_unspecified else str(bind)
    print("Warte auf die HTTPS-Anmeldeseite …", flush=True)
    wait_for_login(domain, authority, (address, int(https_port["published"])))
    Path(".homelab-ready").touch(mode=0o600)
    print(f"Browseradresse: {url}", flush=True)
    if not bind.is_loopback and not bind.is_unspecified:
        print(f"Im DNS {domain} auf {bind} zeigen lassen.")
    subprocess.run(["openssl", "x509", "-in", f"tls/{domain}.crt", "-noout", "-fingerprint", "-sha256"], check=True)
    print(f"Bei lokalem TLS auf dem Browsergerät tls/{domain}.crt prüfen und vertrauen.")
    if env["AUTH_MODE"] == "local":
        migration = services["migrate"]
        bootstrap = next(v for v in migration["volumes"] if v["target"] == "/run/audio-bootstrap")
        password = Path(migration["environment"]["LOCAL_ADMIN_INITIAL_PASSWORD_FILE"])
        if password.is_relative_to("/run/audio-bootstrap"):
            password = Path(bootstrap["source"]) / password.relative_to("/run/audio-bootstrap")
        print(f"Erster Login: {migration['environment']['LOCAL_ADMIN_USERNAME']}, Initialpasswort-Datei {password}")
    else:
        print(f"Entra-Web-Callback: {url}/auth/callback\nKonfiguration: docker compose exec web python -m app.manage configure-entra")
    print("Modellvorbereitung: docker compose logs --tail=30 worker\nFunktionstest: Erste Schritte → Beispiel öffnen → Beispieldatei laden und transkribieren.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=["rechner", "server"])
    parser.add_argument("--domain")
    parser.add_argument("--bind")
    parser.add_argument("--port", type=int)
    parser.add_argument("--http-port", type=int)
    parser.add_argument("--auth", choices=["local", "m365"])
    parser.add_argument("--source-build", action="store_true", help="Entwickler-Build aus diesem Checkout")
    os.umask(0o077)
    try:
        start(parser.parse_args())
    except (ValueError, OSError, subprocess.CalledProcessError, EOFError) as exc:
        parser.exit(1, f"Start nicht abgeschlossen: {exc}\n")
