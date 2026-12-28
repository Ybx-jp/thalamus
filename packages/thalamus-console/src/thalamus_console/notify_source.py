"""The app source's own kinds of notification: the list it declares, and what it sends.

The contract is docs/console-apps.md §Notifications. The source answers `GET notifications`
with its name and its kinds; `SourceKinds` asks every `ASK_S` from a thread of its own, while a
device is on, and keeps the last good list, with when it came, in `source.json` beside the console's other
notification state. So the kinds and their switches stay on the settings page while the
source is down, and a source that has never answered is not there at all.

The source sends by asking the console (`send`): a declared kind, a text, and a page of the
console named by its parts, never by an address, so no target can lie outside it. A kind of
the source's is `source/<id>` everywhere on this side.

One kind may cover the source's sessions: the source then tells the operator about a session
of its own that waits, and `waits.py` leaves those waits to it. It takes them back once the
source has not answered for `SILENT_S`, and both sides go through `Waits.tell`, whose record
is what keeps a wait from being told by both.
"""

from __future__ import annotations

import contextlib
import json
import re
import sys
import threading
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from thalamus_console import app_source, notify
from thalamus_console.app_sessions import APP, HANDLE, Refused

if TYPE_CHECKING:
    from thalamus_console.waits import Waits

ASK_S = 30.0
ASK_TIMEOUT_S = 5.0
# With no device on nothing is asked, and this often it is seen whether one is.
LOOK_S = 2.0
# How long turning a device on waits for the source, so that the page shows its kinds at once.
FIRST_S = 2.0
# Three questions missed. Shorter, and a source being restarted would lose its sessions'
# waits to the console for a moment.
SILENT_S = 90.0

PREFIX = "source/"
KIND_ID = re.compile(r"[a-z][a-z0-9-]{0,40}")
# A view of an app's page: bridge.js's APP_VIEW.
VIEW = re.compile(r"(?!.*\.\.)[A-Za-z0-9._:-]{1,80}(/[A-Za-z0-9._:-]{1,80}){0,11}")
TAG = re.compile(r"[A-Za-z0-9._:/-]{1,100}")
MAX_KINDS = 12
MAX_NAME = 40
MAX_KIND_NAME = 60
MAX_LINE = 200
MAX_TITLE = 100
MAX_BODY = 300


def _text(obj: dict, key: str, what: str, limit: int, required: bool = True) -> str:
    """One line of text, or a refusal that names the field."""
    value = obj.get(key)
    if value is None and not required:
        return ""
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if (not isinstance(value, str) or (required and not text) or len(text) > limit
            or any(unicodedata.category(c) == "Cc" for c in text)):
        raise Refused(400, f"{what} is not a line of at most {limit} characters")
    return text


def checked(answer: Any) -> dict:
    """What a source declared, as it is kept: {"name", "kinds", "covers"}. A list with
    anything out of shape is refused whole."""
    if not isinstance(answer, dict) or not isinstance(answer.get("kinds"), list):
        raise Refused(400, "the source's notifications are not a name and a list of kinds")
    kinds, covers = [], ""
    for k in answer["kinds"]:
        if not isinstance(k, dict) or not isinstance(k.get("id"), str) or not KIND_ID.fullmatch(k["id"]):
            raise Refused(400, "a kind's id is not ^[a-z][a-z0-9-]{0,40}$")
        ident = PREFIX + k["id"]
        if any(ident == seen["id"] for seen in kinds):
            raise Refused(400, f"the kind {k['id']} is declared twice")
        if not isinstance(k.get("on"), bool) or not isinstance(k.get("covers_sessions", False), bool):
            raise Refused(400, f"the kind {k['id']} does not say true or false for on or covers_sessions")
        if k.get("covers_sessions"):
            if covers:
                raise Refused(400, "more than one kind covers the source's sessions")
            covers = ident
        kinds.append({"id": ident, "name": _text(k, "name", f"the kind {k['id']}'s name", MAX_KIND_NAME),
                      "line": _text(k, "line", f"the kind {k['id']}'s line", MAX_LINE), "on": k["on"]})
    if len(kinds) > MAX_KINDS:
        raise Refused(400, f"the source declares more than {MAX_KINDS} kinds")
    name = _text(answer, "name", "the source's name", MAX_NAME, required=bool(kinds))
    return {"name": name, "kinds": kinds, "covers": covers}


def target(opens: Any) -> str:
    """The console page `open` names: an app's, on one of its views."""
    if not isinstance(opens, dict) or not isinstance(opens.get("app"), str) or not APP.fullmatch(opens["app"]):
        raise Refused(400, "open does not name an app")
    view = opens.get("view", "")
    if not isinstance(view, str) or (view and not VIEW.fullmatch(view)):
        raise Refused(400, "open's view is not one an app can show")
    return f"./app.html#{opens['app']}" + (f"/{view}" if view else "")


class SourceKinds:
    """One app source's kinds, as last declared."""

    def __init__(self, state_dir: Path, url: str, token_file: Path | None,
                 now: Callable[[], float] = time.time) -> None:
        self._dir, self._url, self._token, self._now = state_dir, url, token_file, now
        self._lock = threading.Lock()
        self._said = ""
        # Replaced whole, never edited, so a reader needs no lock.
        self._last: dict[str, Any] | None = None
        # A file that cannot be read, or another source's, is as if there were none.
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            raw = json.loads((state_dir / "source.json").read_text(encoding="utf-8"))
            if raw["url"] == url:
                self._last = {"name": raw["name"], "kinds": raw["kinds"], "covers": raw["covers"],
                              "answered": float(raw["answered"])}

    # ---- what it declared ----

    def _ask(self) -> dict:
        wrong = app_source.version_error(self._url, self._token)
        if wrong:
            raise Refused(502, wrong)
        reply = app_source.forward(self._url, self._token, "GET", "notifications", timeout=ASK_TIMEOUT_S)
        if reply.status == 404:
            return {"name": "", "kinds": [], "covers": ""}      # a source with nothing to declare
        try:
            answer = json.loads(reply.body)
        except ValueError:
            answer = None
        if reply.status != 200:
            why = answer.get("error") if isinstance(answer, dict) else ""
            raise Refused(502, f"the app source did not answer its notifications ({reply.status}) {why or ''}".strip())
        return checked(answer)

    def refresh(self) -> None:
        """Ask the source for its kinds. One that fails keeps what it last declared, and
        each new reason is reported once."""
        with self._lock:
            try:
                got = self._ask()
            except Refused as exc:
                if exc.message != self._said:
                    self._said = exc.message
                    print(f"! the app source's notifications: {exc.message}", file=sys.stderr)
                return
            self._said = ""
            self._last = {**got, "answered": self._now()}
            # Every time, for the time alone: a restarted console that read an old one would
            # take the source for silent, and its sessions' waits from it.
            notify.write(self._dir / "source.json",
                         (json.dumps({"version": 1, "url": self._url, **self._last}, indent=2) + "\n").encode())

    def answering(self) -> bool:
        return self._last is not None and self._now() - self._last["answered"] < SILENT_S

    def covering(self) -> str:
        """The kind that covers the source's sessions, or ""."""
        return self._last["covers"] if self._last else ""

    def groups(self) -> tuple[dict[str, Any], ...]:
        """Its kinds as `notify.KINDS` groups them, with when it last answered if it has stopped."""
        last = self._last
        if not last or not last["kinds"]:
            return ()
        return ({"name": last["name"], "kinds": tuple(last["kinds"]),
                 "silent_since": None if self.answering() else int(last["answered"])},)

    def _has(self, kind: str) -> bool:
        return any(k["id"] == kind for g in self.groups() for k in g["kinds"])

    # ---- what it sends ----

    def send(self, body: dict, session_id_of: Callable[[str], str], waits: Waits | None) -> dict:
        """Tell the devices what the source asks to: {"sent", "failed"}, in devices. Both are
        0 when nobody is to be told: no device on, the kind switched off, or a wait already told."""
        kind = body.get("kind")
        if not isinstance(kind, str) or not KIND_ID.fullmatch(kind):
            raise Refused(400, "name a kind the source declares")
        ident = PREFIX + kind
        if not self._has(ident):
            self.refresh()          # a source that has just started, or just added it
        if not self._has(ident):
            raise Refused(400, f"the source does not declare the kind {kind}")
        handle, opens, tag = body.get("session"), body.get("open"), body.get("tag")
        if handle is not None and (not isinstance(handle, str) or not HANDLE.fullmatch(handle)):
            raise Refused(400, "session is not a session handle")
        if tag is not None and (not isinstance(tag, str) or not TAG.fullmatch(tag)):
            raise Refused(400, "tag is not at most 100 letters, digits and ._:/-")
        sid = session_id_of(handle) if handle else ""
        if opens is not None:
            url = target(opens)
        elif sid:
            url = f"./#session={sid}"
        else:
            raise Refused(400, "say what a tap opens: an app's page, or a session that has started")
        message = {"title": _text(body, "title", "the title", MAX_TITLE),
                   "body": _text(body, "body", "the body", MAX_BODY, required=False),
                   "tag": f"source-{tag or time.time_ns()}", "url": url}
        if len(json.dumps(message).encode()) > notify.MAX_PLAINTEXT:
            raise Refused(400, "that is more than one notification can carry")
        if waits is not None and sid and ident == self.covering():
            began = waits.began(sid)
            if began:
                sent, failed, _ = waits.tell(sid, began, ident, message)
                return {"sent": sent, "failed": failed}
        sent, failed, _ = notify.send_all(
            self._dir, notify.recipients(self._dir, ident, groups=self.groups()), message)
        return {"sent": len(sent), "failed": failed}

    def device_on(self) -> None:
        """A device was just turned on, perhaps after a long time in which nothing was asked."""
        asking = threading.Thread(target=self.refresh, daemon=True)
        asking.start()
        asking.join(FIRST_S)

    def run(self) -> None:
        """Ask for ever, while there is a device to notify."""
        while True:
            try:
                if not notify.any_on(self._dir):
                    time.sleep(LOOK_S)
                    continue
                self.refresh()
            except Exception as exc:  # noqa: BLE001 — nothing else would restart this thread
                print(f"! asking the app source for its notifications failed: {exc!r}", file=sys.stderr)
            time.sleep(ASK_S)
