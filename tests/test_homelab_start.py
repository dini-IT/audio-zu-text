# SPDX-License-Identifier: AGPL-3.0-only
import argparse
import importlib.util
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
