#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Check an installed inventory against PyPI advisories without changing its packages."""
import argparse
import concurrent.futures
import datetime
import json
import urllib.parse
import urllib.request
from pathlib import Path


def check(package):
    name, installed = package['name'], package['version']
    # CPU wheels use upstream's public version plus a build marker.
    public_version = installed.removesuffix('+cpu')
    url = 'https://pypi.org/pypi/' + urllib.parse.quote(name, safe='') + '/' + urllib.parse.quote(public_version, safe='') + '/json'
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            advisories = json.load(response).get('vulnerabilities', [])
    except Exception as error:
        return {'name': name, 'version': installed, 'error': type(error).__name__}
    findings = []
    for advisory in advisories:
        if advisory.get('withdrawn'):
            continue
        ids = {advisory['id'], *advisory.get('aliases', [])}
        findings.append({'id': advisory['id'], 'aliases': sorted(ids),
                         'fixed_in': advisory.get('fixed_in', [])})
    return {'name': name, 'version': installed, 'findings': findings}


def audit(inventory):
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        packages = list(executor.map(check, inventory['python_packages']))
    blockers = [p for p in packages if p.get('error') or p.get('findings')]
    return {'checked_on': datetime.date.today().isoformat(), 'source': 'PyPI vulnerability metadata',
            'packages': packages, 'blocking_packages': len(blockers)}, bool(blockers)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report, failed = audit(json.loads(args.inventory.read_text()))
    args.output.write_text(json.dumps(report, indent=2))
    print(f"Checked {len(report['packages'])} packages; {report['blocking_packages']} blocking packages. See {args.output}.")
    raise SystemExit(1 if failed else 0)
