# SPDX-License-Identifier: AGPL-3.0-only
import importlib.util
import datetime
import io
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location('dependency_audit', Path(__file__).parents[1] / 'scripts/audit_dependencies.py')
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def test_dependency_exceptions_do_not_hide_other_versions_or_new_advisories(monkeypatch):
    class ReviewDate(datetime.date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 4)
    monkeypatch.setattr(checker.datetime, 'date', ReviewDate)
    advisory = {'id': 'GHSA-75m9-98v2-hjpm', 'aliases': ['CVE-2026-31221']}
    monkeypatch.setattr(checker.urllib.request, 'urlopen', lambda *a, **k: io.BytesIO(json.dumps({'vulnerabilities': [advisory]}).encode()))
    pinned = checker.check({'name': 'pytorch-lightning', 'version': '2.5.5'})
    assert pinned['findings'][0]['documented_exception']
    other = checker.check({'name': 'pytorch-lightning', 'version': '2.5.6'})
    assert not other['findings'][0]['documented_exception']
    advisory.update(id='NEW-ADVISORY', aliases=[])
    new = checker.check({'name': 'pytorch-lightning', 'version': '2.5.5'})
    assert not new['findings'][0]['documented_exception']
    advisory.update(id='GHSA-75m9-98v2-hjpm', aliases=['CVE-2026-31221'])
    monkeypatch.setattr(checker, 'EXCEPTIONS_UNTIL', datetime.date(2026, 12, 3))
    expired = checker.check({'name': 'pytorch-lightning', 'version': '2.5.5'})
    assert not expired['findings'][0]['documented_exception']


def test_dependency_audit_fails_closed_on_unavailable_metadata(monkeypatch):
    def unavailable(*args, **kwargs):
        raise TimeoutError()
    monkeypatch.setattr(checker.urllib.request, 'urlopen', unavailable)
    report, failed = checker.audit({'python_packages': [{'name': 'Flask', 'version': '3.1.3'}]})
    assert failed
    assert report['blocking_packages'] == 1
    assert report['packages'][0]['error'] == 'TimeoutError'
