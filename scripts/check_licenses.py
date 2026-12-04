#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Check license declarations in Git-tracked project files (standard library only)."""

import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
IDENTIFIER = "AGPL-3.0-only"
VENDOR = "app/static/vendor/swagger-ui/"
NOTICE_FILES = ("LICENSE", "NOTICE", "VERSION", "swagger-ui-bundle.js.LICENSE.txt")
MODEL_LICENSES = {'app/model_licenses/whisper-LICENSE.txt', 'app/model_licenses/CC-BY-4.0.txt'}
HEADER = re.compile(
    r"(?:# |// |/\* |<!-- |\{# )?"
    r"SPDX-License-Identifier: ([^\s]+)"
    r"(?: \*/| -->| #\})?"
)


def identifiers(path):
    """Recognize a complete declaration line near the start, not a code string."""
    with path.open("rb") as source:
        prefix = source.read(2048).decode("utf-8", errors="replace")
    return [match.group(1) for line in prefix.splitlines()[:5]
            if (match := HEADER.fullmatch(line.strip()))]


def main():
    paths = set(subprocess.check_output(
        ["git", "ls-files", "-z"], cwd=ROOT
    ).decode("utf-8").strip("\0").split("\0"))
    errors = []
    checked = 0
    for name in sorted(paths):
        if name == "LICENSE" or name.startswith(VENDOR) or name in MODEL_LICENSES:
            continue
        path = ROOT / name
        if not path.is_file():
            errors.append(f"{name}: tracked file is missing")
            continue
        declarations = identifiers(path)
        if not declarations and name + ".license" in paths:
            declarations = identifiers(ROOT / (name + ".license"))
        if declarations != [IDENTIFIER]:
            errors.append(f"{name}: expected one {IDENTIFIER} declaration or tracked .license sidecar")
        checked += 1

    # A vendor exception must retain its upstream notices; it does not relicense
    # the bundle or certify the licenses of all transitive dependencies.
    for name in ("LICENSE", "LICENSING.md", "THIRD_PARTY_NOTICES.md",
                 *(VENDOR + name for name in NOTICE_FILES), *MODEL_LICENSES):
        path = ROOT / name
        if name not in paths or not path.is_file() or not path.stat().st_size:
            errors.append(f"{name}: required license/provenance file is missing or empty")

    if errors:
        print("License declaration check failed:")
        print("\n".join(errors))
        return 1
    print(f"License declarations OK: {checked} first-party files; vendor notices preserved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
