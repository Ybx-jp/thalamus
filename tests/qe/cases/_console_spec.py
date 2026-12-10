"""Which console surfaces the design board specifies, and which of them `src/` serves.

The console's design lives in Penpot, file *Thalamus console — living design space*
(`f94d4a33-8a31-8063-8008-84d80d45e63d`); the repos view is page 1 (frames 01–59 with the
index at `00a` and the redlines at `08`), and the source proxy is specified by handoff note N1.
The console has no screens of its own for an app's data: they live in an app the app source
serves, shown full page in `app.html`. Cases written from the design cite a frame by its
number, the way the board's own index does.

Most of that is unbuilt as this is written, and the cases against it are written
anyway: the oracle should exist before the code it judges, not be fitted to it
afterwards. Each such case declares a `Substrate.CONSOLE_UNBUILT_*` member, so it
SKIPS — naming the surface it waits for — until the probe below sees the surface in
the tree, and arms itself in the commit that lands it.

**The failure that design invites** is a skip that outlives its reason: the surface
lands under a name the probe does not look for, and its cases skip green forever.
`CASE` below is the guard. Each surface carries a second, looser probe — a hint that
something of it has been built — and a hint without an armed probe is red, naming the
surface. Probe and hint are deliberately different evidence (a served route versus a
word in the client), so renaming the route trips the guard rather than both.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ._console_rig import CONSOLE_PKG, SERVER_PY, STATIC_DIR

PENPOT_FILE = "f94d4a33-8a31-8063-8008-84d80d45e63d"


def _read(path: Path) -> str:
    try:
        return path.read_text(errors="replace")
    except OSError:
        return ""


def _served_static(name: str) -> bool:
    """A page is served when the file exists AND `STATIC` routes it."""
    return (STATIC_DIR / name).exists() and f'"/{name}"' in _read(SERVER_PY)


def _client_text() -> str:
    return "\n".join(_read(p) for p in sorted(STATIC_DIR.glob("*"))
                     if p.suffix in (".js", ".html"))


@dataclass(frozen=True)
class Surface:
    key: str
    board: str  # where on the board it is specified

    def served(self) -> bool:
        server = _read(SERVER_PY)
        if self.key == "app-source-api":
            return '"/api/source/"' in server
        if self.key == "repos":
            return (bool(re.search(r'"/api/(repos|checkouts?)\b', server))
                    or _served_static("repos.html"))
        raise KeyError(self.key)

    def hint(self) -> str:
        """Evidence that some of this surface exists, or "" for none."""
        if self.key == "app-source-api":
            if (CONSOLE_PKG / "app_source.py").exists():
                return "thalamus_console/app_source.py exists"
            if "--app-source" in _read(CONSOLE_PKG / "plugin.py"):
                return "plugin.py declares --app-source"
        if self.key == "repos":
            text = _client_text()
            # Frame 01: the roster's entry control is the word REPOS, upper case.
            if re.search(r"\bREPOS\b", text):
                return "the client carries the REPOS entry control (frame 01)"
            server = _read(SERVER_PY)
            for route in ("/api/stage", "/api/commit", "/api/push", "/api/upstream"):
                if f'"{route}' in server:
                    return f"server.py routes {route}"
        return ""


SURFACES = {
    "app-source-api": Surface("app-source-api", "N1 — the console has no app source API; the proxy "
                                    "/api/source/ -> <source>/v1/console/"),
    "repos": Surface("repos", "page 1, frames 01–59; redlines at 08"),
}


def surface_served(key: str) -> bool:
    return SURFACES[key].served()
