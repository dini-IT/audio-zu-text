#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Emit installed Python and Debian package/license metadata for release review."""
import hashlib
import importlib.metadata
import json
import platform
import subprocess
from pathlib import Path


def inventory():
    packages = []
    for distribution in sorted(importlib.metadata.distributions(), key=lambda d: d.metadata['Name'].lower()):
        meta = distribution.metadata
        notices = []
        for item in distribution.files or []:
            name = str(item)
            if any(part.lower().startswith(('license', 'copying', 'notice')) for part in Path(name).parts):
                path = distribution.locate_file(item)
                if path.is_file():
                    notices.append({'path': name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        packages.append({'name': meta['Name'], 'version': distribution.version,
                         'license_expression': meta.get('License-Expression'),
                         'license': meta.get('License'),
                         'classifiers': [v for v in meta.get_all('Classifier', []) if v.startswith('License ::')],
                         'project_urls': meta.get_all('Project-URL', []), 'notice_files': notices})
    result = subprocess.run(['dpkg-query', '-W', '-f=${Package}\t${Version}\n'],
                            capture_output=True, text=True, check=True)
    system = []
    for line in result.stdout.splitlines():
        name, version = line.split('\t', 1)
        copyright = Path('/usr/share/doc') / name / 'copyright'
        system.append({'name': name, 'version': version, 'copyright_file': str(copyright),
                       'copyright_sha256': hashlib.sha256(copyright.read_bytes()).hexdigest() if copyright.is_file() else None})
    os_release = platform.freedesktop_os_release()
    return {'python': platform.python_version(), 'architecture': platform.machine(),
            'os_release': {key: os_release.get(key) for key in ('ID', 'VERSION_ID', 'VERSION_CODENAME')},
            'python_packages': packages, 'debian_packages': system,
            'note': 'Declared metadata, not a legal compatibility determination. Preserve installed license files.'}


if __name__ == '__main__':
    print(json.dumps(inventory(), indent=2, sort_keys=True))
