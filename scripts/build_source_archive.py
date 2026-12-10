#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Bundle this build's project sources, never the operator's runtime data."""
import argparse
import gzip
import hashlib
import io
import json
import tarfile
from pathlib import Path

ROOT_FILES = {
    '.dockerignore', '.editorconfig', '.env.example', '.gitignore',
    'Dockerfile', 'compose.yaml', 'compose.build.yaml', 'compose.test.yaml', 'alembic.ini', 'start.sh',
    'README.md', 'GLOSSARY.md', 'LICENSE', 'LICENSING.md', 'THIRD_PARTY_NOTICES.md',
    'CONTRIBUTING.md', 'SECURITY.md', 'CHANGELOG.md', 'VERSION', 'VERSION.license',
    'requirements.txt', 'requirements-cpu.txt', 'requirements-mcp.txt', 'requirements-worker.txt',
}
ROOT_DIRS = {'.github', 'app', 'caddy', 'docs', 'migrations', 'scripts', 'tests'}
EXCLUDED_DIRS = {'.git', '__pycache__', '.pytest_cache', '.venv', 'data', 'backups', 'tls', 'private', 'reports'}
EXCLUDED_SUFFIXES = {'.pyc', '.pem', '.key', '.p12', '.pfx', '.cookies', '.dump', '.sql',
                     '.sqlite', '.sqlite3', '.wav', '.mp3', '.m4a', '.mp4', '.opus', '.flac', '.ogg', '.webm'}


def source_files(root):
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root)
        if relative.parts[0] not in ROOT_DIRS and relative.as_posix() not in ROOT_FILES:
            continue
        if any(part in EXCLUDED_DIRS or part.startswith('.venv-') for part in relative.parts):
            continue
        if path.name.startswith('.env') and relative.as_posix() != '.env.example':
            continue
        if path.suffix.lower() in EXCLUDED_SUFFIXES and relative.as_posix() != 'app/static/sample/sonntag.m4a':
            continue
        if path.is_symlink():
            raise ValueError(f'Source symlinks must be replaced with reviewed files: {relative}')
        if path.is_file():
            yield path, relative.as_posix()


def build(root, output):
    root = Path(root).resolve()
    files = list(source_files(root))
    names = {name for _, name in files}
    required = {'LICENSE', 'Dockerfile', 'compose.yaml', 'start.sh', 'app/__init__.py',
                'scripts/build_source_archive.py', 'docs/installation.md'}
    if missing := required - names:
        raise ValueError(f'Incomplete project sources: {sorted(missing)}')
    manifest = {}
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', filename='', mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode='w') as archive:
            for path, name in files:
                data = path.read_bytes()
                manifest[name] = hashlib.sha256(data).hexdigest()
                entry = tarfile.TarInfo('audio-zu-text/' + name)
                entry.size = len(data)
                entry.mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
                archive.addfile(entry, io.BytesIO(data))
            data = (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode()
            entry = tarfile.TarInfo('audio-zu-text/SOURCE_MANIFEST.json')
            entry.size = len(data)
            entry.mode = 0o644
            archive.addfile(entry, io.BytesIO(data))
    return len(files)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(f'Bundled {build(args.root, args.output)} project files.')
