# SPDX-License-Identifier: AGPL-3.0-only
import argparse
import importlib.util
import os
import shutil
import ssl
import subprocess
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("start_homelab", Path(__file__).parents[1] / "scripts/start_homelab.py")
wizard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wizard)


def test_profiles_are_private_and_never_overwrite(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    wizard.create_profile({"SECRET_KEY": "first"})
    assert Path(".env").stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        wizard.create_profile({"SECRET_KEY": "later"})
    assert Path(".env").read_text() == "SECRET_KEY=first\n"


def test_new_profiles_enforce_binding_and_own_ports(monkeypatch):
    for key in ("AUTH_MODE", "BIND_ADDRESS", "APP_DOMAIN", "IMAGE_PREFIX", "IMAGE_TAG"):
        monkeypatch.delenv(key, raising=False)
    args = argparse.Namespace(target="rechner", domain=None, bind=None, port=28443, http_port=28080, auth=None)
    result = wizard.new_profile(args, False)
    assert (result["APP_DOMAIN"], result["BIND_ADDRESS"], result["AUTH_MODE"]) == ("localhost", "127.0.0.1", "local")
    args.http_port = args.port
    with pytest.raises(ValueError, match="HTTP-Port"):
        wizard.new_profile(args, False)
    args.target, args.domain, args.bind = "server", "audio.home.arpa", "0.0.0.0"
    with pytest.raises(ValueError, match="LAN-IP"):
        wizard.new_profile(args, False)


# The release uses a private certificate and the server hostname may not yet resolve.
@pytest.fixture
def https_login(tmp_path, monkeypatch):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    monkeypatch.chdir(tmp_path)
    scripts = Path("scripts")
    scripts.mkdir()
    cert_script = scripts / "create_local_certificate.sh"
    shutil.copy(Path(wizard.__file__).with_name(cert_script.name), cert_script)
    domain = "audio.home.arpa"
    subprocess.run(["sh", str(cert_script)], check=True, env={**os.environ, "APP_DOMAIN": domain})
    requests, replies, names = [], [], []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append((self.path, self.headers["Host"]))
            status, body = replies.pop(0)
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(f"tls/{domain}.crt", f"tls/{domain}.key")
    context.set_servername_callback(lambda sock, name, ctx: names.append(name))
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield domain, server.server_address, replies, requests, names
        finally:
            server.shutdown()
            thread.join()


def test_wait_for_login_retries_until_app_html_is_served_over_https(https_login):
    domain, endpoint, replies, requests, names = https_login
    authority = f"{domain}:{endpoint[1]}"
    replies.extend([(502, b""), (200, b""), (200, b"<html>Wartung</html>"),
                    (200, b'<html><meta name="csrf-token"><form><input name="csrf_token"></form></html>')])
    wizard.wait_for_login(domain, authority, endpoint, timeout=10)
    assert requests == [("/auth/login", authority)] * 4
    assert names == [domain] * 4


def test_wait_for_login_accepts_unconfigured_m365_setup(https_login):
    domain, endpoint, replies, _, _ = https_login
    replies.append((200, b'<html><meta name="csrf-token"><a href="/auth/setup">Einrichtung</a></html>'))
    wizard.wait_for_login(domain, domain, endpoint, timeout=3)


def test_wait_for_login_times_out_on_redirect(https_login):
    domain, endpoint, replies, requests, _ = https_login
    replies.append((302, b""))
    with pytest.raises(ValueError, match="HTTP 302"):
        wizard.wait_for_login(domain, domain, endpoint, timeout=0.5)
    assert requests == [("/auth/login", domain)]


def test_wait_for_login_checks_certificate_hostname(https_login):
    domain, endpoint, _, requests, _ = https_login
    other = "other.home.arpa"
    shutil.copyfile(f"tls/{domain}.crt", f"tls/{other}.crt")
    with pytest.raises(ValueError, match=r"curl: \(60\)"):
        wizard.wait_for_login(other, other, endpoint, timeout=0.5)
    assert requests == []
