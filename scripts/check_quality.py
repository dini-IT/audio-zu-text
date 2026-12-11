#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Run the same digest-pinned checks on developer machines and GitHub runners."""

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Existing files adopt full Ruff checks and formatting on their first edit.
ADOPTION_BASE = "99d67b134f8ff415700e9fc24d0373bcc0984f43"
RUFF = "ghcr.io/astral-sh/ruff:0.17.6-alpine@sha256:497205d67704b5a595a05778b48084e72a8cfa70e4f413f015d16ec17af41fd6"
ACTIONLINT = "rhysd/actionlint:1.7.12@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667"


def git_paths(*args):
    output = subprocess.check_output(["git", *args], cwd=ROOT)
    return {os.fsdecode(p) for p in output.split(b"\0") if p}


def run(image, program, args, files):
    if files:
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "-v",
                f"{ROOT}:/repo:ro",
                "-w",
                "/repo",
                "--entrypoint",
                program,
                image,
                *args,
                "--",
                *sorted(files),
            ],
            check=True,
        )


def main():
    untracked = git_paths("ls-files", "-z", "--others", "--exclude-standard")
    files = {p for p in git_paths("ls-files", "-z") | untracked if (ROOT / p).is_file()}
    changed = (
        git_paths("diff", "--name-only", "-z", "--no-renames", ADOPTION_BASE)
        | untracked
    )
    python = {p for p in files if p.endswith(".py")}
    run(
        RUFF,
        "ruff",
        ["check", "--isolated", "--no-cache", "--select", "E9,F63,F7,F82"],
        python,
    )
    run(
        RUFF,
        "ruff",
        ["check", "--isolated", "--no-cache", "--select", "E4,E7,E9,F,I"],
        python & changed,
    )
    run(
        RUFF,
        "ruff",
        ["format", "--isolated", "--no-cache", "--check"],
        python & changed,
    )
    run(
        ACTIONLINT, "shellcheck", [], [p for p in files if p.endswith((".sh", ".bash"))]
    )
    run(
        ACTIONLINT,
        "actionlint",
        [],
        [
            p
            for p in files
            if p.startswith(".github/workflows/") and p.endswith((".yml", ".yaml"))
        ],
    )


if __name__ == "__main__":
    main()
