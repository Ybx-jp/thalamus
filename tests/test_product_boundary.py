"""
Thalamus is the public framework; a product built on it is a client, never a part of it.

Interfaces: the text of every tracked file this repository ships or documents.
Infrastructure: `git ls-files`; no network.
Scope: the console and the core name no product built on them and none of the operator's own
jobs, apps or item kinds. A product reaches the console through the app-source contract
(`app_source.openapi.json`) and the console's generic app tools, and supplies its own words, kinds
and checks through them, so nothing here needs its name. An import gate cannot see this: the
leak it guards against is a concept rebuilt in the console's own code, not an import.
Tests are inside the scan: a fixture is shipped text too, and the leak this guards against
has turned up in fixtures as often as in code. `ledger/` is outside it, being a record of what
was claimed when, and so is this file, which has to spell the words it forbids.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SELF = Path(__file__).resolve().relative_to(ROOT).as_posix()

SCANNED = ("src/", "packages/", "docs/", "arch/", "config/", "tests/", "tools/", ".claude/", ".github/",
           "README.md", "CONTRIBUTING.md", "CLAUDE.md")
TEXT = (".py", ".js", ".mjs", ".html", ".css", ".json", ".md", ".yaml", ".yml", ".toml", ".txt", ".sh")
# A product on top of thalamus, and the operator's own jobs, apps and item kinds on it.
FORBIDDEN = re.compile(
    r"(?<![a-z])(?:sensorium|chess|lichess)(?![a-z])|resume-workbench|experience-library|career-journal"
    r"|career-library|career-evidence-staleness|chess-game|journal-entry|tune-from-ratings",
    re.IGNORECASE)


def _shipped() -> list[Path]:
    out = subprocess.run(["git", "ls-files", "--", *SCANNED], cwd=ROOT, capture_output=True, text=True, check=True)
    return [ROOT / line for line in out.stdout.splitlines()
            if line.endswith(TEXT) and line != SELF and (ROOT / line).is_file()]


def test_the_scan_reaches_the_console_and_the_core():
    files = {p.relative_to(ROOT).as_posix() for p in _shipped()}
    assert "packages/thalamus-console/src/thalamus_console/app_sessions.py" in files
    assert "packages/thalamus-console/src/thalamus_console/app_source.openapi.json" in files
    assert "src/thalamus/harness/app_tools.py" in files
    assert "docs/console.md" in files
    assert "tests/test_console_app_sessions.py" in files and "tests/qe/retirements.json" in files
    assert SELF not in files


def test_nothing_shipped_names_a_product_or_the_operators_own_jobs():
    hits = []
    for path in _shipped():
        for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            m = FORBIDDEN.search(line)
            if m:
                hits.append(f"{path.relative_to(ROOT)}:{n}: {m.group(0)}")
    assert hits == [], "\n".join(hits)


def test_the_pattern_holds_its_words_whole():
    assert FORBIDDEN.search("a Sensorium job") and FORBIDDEN.search("the chess app")
    assert FORBIDDEN.search("board_chess.py") and FORBIDDEN.search("SENSORIUM_HOME")
    assert not FORBIDDEN.search("touchesSubgraphStrategy") and not FORBIDDEN.search("purchess")
