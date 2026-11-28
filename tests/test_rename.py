"""The v0.2 rename is complete: the previous project name appears only in CHANGELOG.md."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Built from pieces so this file does not itself contain the old name.
OLD_NAME = "pri" + "veil"


def _tracked_files() -> list[Path]:
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout (e.g. running from an sdist)")
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"],
        check=True,
        capture_output=True,
    ).stdout
    return [ROOT / name for name in out.decode("utf-8").split("\0") if name]


def test_old_project_name_only_in_changelog():
    offenders = []
    for path in _tracked_files():
        rel = path.relative_to(ROOT).as_posix()
        if rel == "CHANGELOG.md" or not path.is_file():
            continue
        if OLD_NAME in rel.lower():
            offenders.append(rel)
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore")
        if OLD_NAME in text.lower():
            offenders.append(rel)
    assert offenders == []


def test_changelog_records_the_rename():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"Renamed from {OLD_NAME} to veilkit" in changelog
