"""tools/git-hooks/pre-commit refuses a commit whose staged bytes name this machine.

The hook is run in a scratch repository holding a copy of itself and of the scanner it
imports, so the test commits nothing to this checkout. The leak is this box's own home
directory, read at runtime, in both spellings the scanner matches.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
COPY = ("tools/git-hooks/pre-commit", "tests/qe/__init__.py", "tests/qe/model.py",
        "tests/qe/cases/__init__.py", "tests/qe/cases/published_host_addresses.py")


@pytest.fixture
def scratch(tmp_path: Path) -> Path:
    if Path.home().name in {"op", "u", "user", "someone", "dev", "x", "root", ""}:
        pytest.skip("a placeholder home directory names nobody, so there is nothing to leak")
    for rel in COPY:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / rel, tmp_path / rel)
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True, env=env)
    return tmp_path


def _run(repo: Path, name: str, text: str) -> subprocess.CompletedProcess:
    (repo / name).write_text(text)
    subprocess.run(["git", "add", name], cwd=repo, check=True)
    return subprocess.run(["python3", str(repo / "tools/git-hooks/pre-commit")], cwd=repo,
                          capture_output=True, text=True)


def test_clean_staged_file_passes(scratch: Path) -> None:
    out = _run(scratch, "ok.txt", "path = '/home/op/code/thalamus'\n")
    assert out.returncode == 0, out.stderr


def test_home_directory_is_refused(scratch: Path) -> None:
    out = _run(scratch, "leak.txt", f"path = '{Path.home()}/code'\n")
    assert out.returncode == 1
    assert "leak.txt" in out.stderr


def test_flattened_home_directory_is_refused(scratch: Path) -> None:
    flat = re.sub(r"[/._]", "-", str(Path.home()))
    out = _run(scratch, "leak.md", f"corpus=~/.claude/projects/{flat}-code-x\n")
    assert out.returncode == 1
    assert "leak.md" in out.stderr


def test_only_the_staged_bytes_are_read(scratch: Path) -> None:
    """A leak fixed in the working tree but still staged is refused; the commit carries the index."""
    out = _run(scratch, "f.txt", f"{Path.home()}\n")
    assert out.returncode == 1
    (scratch / "f.txt").write_text("clean\n")
    again = subprocess.run(["python3", str(scratch / "tools/git-hooks/pre-commit")], cwd=scratch,
                           capture_output=True, text=True)
    assert again.returncode == 1
