# SPDX-License-Identifier: AGPL-3.0-only
import importlib.util
import io
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('dependency_audit', Path(__file__).parents[1] / 'scripts/audit_dependencies.py')
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


@pytest.mark.parametrize("name,version,advisory", [
    ("torch", "2.11.0+cpu", "CVE-2025-3000"),
    ("lightning", "2.5.5", "CVE-2026-58659"),
    ("pytorch-lightning", "2.5.5", "CVE-2026-31221"),
    ("setuptools", "81.0.0", "CVE-2026-59890"),
    ("setuptools", "81.0.0", "GHSA-xmj3-9gf7-h52w"),
])
def test_former_exceptions_block_the_audit(monkeypatch, name, version, advisory):
    payload = json.dumps({"vulnerabilities": [{"id": advisory}]}).encode()
    monkeypatch.setattr(checker.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(payload))
    report, failed = checker.audit({"python_packages": [{"name": name, "version": version}]})
    assert failed and report["blocking_packages"] == 1
    assert report["packages"][0]["findings"][0]["id"] == advisory


def test_dependency_audit_fails_closed_on_unavailable_metadata(monkeypatch):
    def unavailable(*args, **kwargs):
        raise TimeoutError()
    monkeypatch.setattr(checker.urllib.request, 'urlopen', unavailable)
    report, failed = checker.audit({'python_packages': [{'name': 'Flask', 'version': '3.1.3'}]})
    assert failed
    assert report['blocking_packages'] == 1
    assert report['packages'][0]['error'] == 'TimeoutError'
