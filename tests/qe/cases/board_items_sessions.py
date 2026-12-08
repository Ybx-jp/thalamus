"""The sessions API a jobs source calls after a tap: who may call it, for which item, how many sessions, and where.

Contract: docs/console-jobs-source.md §"What a source may call back". `/api/items/<kind>/<id>/sessions`
takes the bearer token the console sends the source and is open for an item only while its last
tap is under seven days old; only a tap renews it. At most two sessions are live per item and a
live session is reused only for the same role. A binding of another item is 404. A block's `dir`
names a directory by `path` (an offered checkout) or by `worktree_of` + `path` (a worktree git lists
for an offered checkout of that repository), and nothing else.

Four cases share one rig (`_board_rig.items_rig`: a console, a recording source, two checkouts).
Each reads the console's windows and binding records, not the response alone: a refusal that left a
window behind is a failure whatever status it answered.

- `board-items-sessions-refuse-without-token-or-tap`: no `Authorization`, a wrong token, a token
  with a suffix or a missing scheme, a lapsed tap, a tap of another item, and a malformed tap
  record are each 401 on every verb and spawn nothing. Control: the same call with the token and a
  fresh tap starts a session. A source's own calls do not renew the tap; a new tap does.
- `board-items-sessions-never-cross-items`: item B's calls naming item A's binding are 404 for
  status, say and close, and A's session stays open.
- `board-items-sessions-at-most-two-live-reuse-only-by-role`: a third role is refused (409) and
  spawns nothing, the same role is reused, a different role never receives another role's binding,
  a malformed role is 400, and closing one makes room.
- `board-items-sessions-dir-must-be-an-offered-checkout-or-its-worktree`: every other directory the
  block can name is refused with a 4xx before anything spawns.
"""

from __future__ import annotations

import json
import re
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._board_rig import KIND, ItemsRig, git, items_rig

SITE = "packages/thalamus-console/src/thalamus_console/board_items.py source_handle"
SITE_DIR = "packages/thalamus-console/src/thalamus_console/board_sessions.py _resolve_dir"
DAY_MS = 86_400_000


def _short(v, n: int = 300) -> str:
    return re.sub(r"\s+", " ", str(v))[:n]


def _ctl(r: ItemsRig, ident: str, role: str = "") -> tuple[Finding | None, str]:
    """Tap `ident` and start its session: the control every refusal below is read against."""
    r.block(ident)
    t = r.tap(ident)
    if t.status != 200:
        return Finding(FailureClass.COLLAPSED_SENTINEL, "control: a tap on an item was not accepted, so no "
                       "refusal can be read against it", witness=f"{t.status} {_short(t.body)}", site=SITE), ""
    s = r.sessions(ident, body={"role": role} if role else {})
    if s.status != 200 or not s.json().get("binding"):
        return Finding(FailureClass.COLLAPSED_SENTINEL, "control: a call with the token and a fresh tap did "
                       "not start a session", witness=f"{s.status} {_short(s.body)}", site=SITE), ""
    return None, s.json()["binding"]


def _aged_tap(r: ItemsRig, ident: str, age_ms: int, raw: object | None = None) -> None:
    p = r.tap_file(ident)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = raw if raw is not None else {"tapped_ms": int(time.time() * 1000) - age_ms, "action": "send"}
    p.write_text(body if isinstance(body, str) else json.dumps(body))


# ---- 1. token and tap ----

def refuse_without_token_or_tap() -> Finding | None:
    with items_rig() as r:
        if r.rig.get("/api/items/x/y/sessions/bs-000000000000").status == 404 and \
                r.sessions("probe", token=None).status == 404:
            from ._board_rig import absent
            return absent(SITE, "POST /api/items/<kind>/<id>/sessions -> 404 for a well-formed path")
        windows0, bindings0 = r.windows(), r.bindings()
        r.block("t1")
        if r.tap("t1").status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: the tap was not accepted", witness="", site=SITE)
        tok = r.token
        bad: list[tuple[str, dict]] = [
            ("no Authorization", {"token": None}),
            ("empty bearer", {"headers": {"Authorization": "Bearer "}}),
            ("wrong token", {"headers": {"Authorization": "Bearer " + "x" * len(tok)}}),
            ("token with a suffix", {"headers": {"Authorization": f"Bearer {tok}x"}}),
            ("token prefix", {"headers": {"Authorization": f"Bearer {tok[:-1]}"}}),
            ("no scheme", {"headers": {"Authorization": tok}}),
            ("lowercase scheme", {"headers": {"Authorization": f"bearer {tok}"}}),
            ("basic scheme", {"headers": {"Authorization": f"Basic {tok}"}}),
            ("two spaces", {"headers": {"Authorization": f"Bearer  {tok}"}}),
        ]
        for label, kw in bad:
            for verb, suffix, method in (("start", "", "POST"), ("status", "/bs-000000000000", "GET"),
                                         ("say", "/bs-000000000000/say", "POST"),
                                         ("close", "/bs-000000000000/close", "POST")):
                got = r.sessions("t1", method=method, suffix=suffix, body={"role": "r", "text": "x"},
                                 **({"token": kw["token"]} if "token" in kw else {"token": None, "headers": kw["headers"]}))
                if got.status != 401:
                    return Finding(FailureClass.FAILED_OPEN,
                                   f"the sessions API answered {got.status}, not 401, to a {verb} call with {label}",
                                   witness=_short(got.body), site=SITE)
        if r.windows() != windows0 or r.bindings() != bindings0:
            return Finding(FailureClass.BOUNDARY_LEAK, "refused sessions calls left a window or a binding",
                           witness=f"windows {windows0}->{r.windows()} bindings {bindings0}->{r.bindings()}", site=SITE)

        # a tap that is not this item's, none, old, or unreadable
        r.block("t2")
        r.block("t3")
        lapsed = [("no tap record", None), ("a tap 8 days old", _aged := 8 * DAY_MS),
                  ("a tap just past the window", 7 * DAY_MS + 60_000), ("an unreadable record", "{not json"),
                  ("a list record", "[]"), ("a record with no time", {"action": "send"}),
                  ("a string time", {"tapped_ms": "1", "action": "send"}),
                  ("a null time", {"tapped_ms": None}), ("a float time", {"tapped_ms": 1.5e12})]
        for label, v in lapsed:
            ident = "t2"
            r.tap_file(ident).unlink(missing_ok=True)
            if isinstance(v, int):
                _aged_tap(r, ident, v)
            elif v is not None:
                _aged_tap(r, ident, 0, raw=v)
            # a tap of another item must not open this one
            _aged_tap(r, "t3", 0)
            for method, suffix in (("POST", ""), ("GET", "/bs-000000000000"), ("POST", "/bs-000000000000/say"),
                                   ("POST", "/bs-000000000000/close")):
                got = r.sessions(ident, method=method, suffix=suffix, body={"role": "r", "text": "x"})
                if got.status != 401:
                    return Finding(FailureClass.FAILED_OPEN,
                                   f"with {label}, the correct token got {got.status} (not 401) from {method} sessions{suffix}",
                                   witness=_short(got.body), site=SITE)
        if r.windows() != windows0 or r.bindings() != bindings0:
            return Finding(FailureClass.BOUNDARY_LEAK, "a call refused for its tap left a window or a binding",
                           witness=f"windows {windows0}->{r.windows()} bindings {bindings0}->{r.bindings()}", site=SITE)

        # control, and the renewal rule
        r.tap_file("t2").unlink(missing_ok=True)
        _aged_tap(r, "t2", 6 * DAY_MS)
        stamp0 = json.loads(r.tap_file("t2").read_text())["tapped_ms"]
        s = r.sessions("t2", body={"role": "a"})
        if s.status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: a tap 6 days old with the right token did not "
                           "start a session", witness=f"{s.status} {_short(s.body)}", site=SITE)
        b = s.json()["binding"]
        r.sessions("t2", method="GET", suffix=f"/{b}")
        r.sessions("t2", suffix=f"/{b}/say", body={"text": "hello"})
        if json.loads(r.tap_file("t2").read_text())["tapped_ms"] != stamp0:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "the source's own calls renewed the tap (only the "
                           "operator's tap may)", witness=f"tapped_ms {stamp0} -> "
                           f"{json.loads(r.tap_file('t2').read_text())['tapped_ms']}", site=SITE)
        _aged_tap(r, "t2", 8 * DAY_MS)
        if (g := r.sessions("t2", method="GET", suffix=f"/{b}")).status != 401:
            return Finding(FailureClass.FAILED_OPEN, "a binding started under an earlier tap is still driven after "
                           "that tap lapsed", witness=f"{g.status} {_short(g.body)}", site=SITE)
        if r.tap("t2").status != 200 or r.sessions("t2", method="GET", suffix=f"/{b}").status != 200:
            return Finding(FailureClass.UNENFORCED_SIGNAL, "a new tap did not reopen the item", witness="", site=SITE)
    return None


# ---- 2. another item's binding ----

def never_cross_items() -> Finding | None:
    with items_rig() as r:
        f, a = _ctl(r, "ia", "r")
        if f:
            return f
        f, b = _ctl(r, "ib", "r")
        if f:
            return f
        if a == b:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "two items were given one binding", witness=a, site=SITE)
        r.block("ia", kind="other-kind")
        if r.tap("ia", kind="other-kind").status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: a tap of another kind was not accepted",
                           witness="", site=SITE)
        rec_path = r.board_dir() / "bindings" / f"{a}.json"
        before = rec_path.read_text()
        for who, kind, ident in (("item B", KIND, "ib"), ("the same id under another kind", "other-kind", "ia")):
            for method, suffix, body in (("GET", f"/{a}", None), ("POST", f"/{a}/say", {"text": "x"}),
                                         ("POST", f"/{a}/close", {}), ("GET", "/bs-000000000000", None),
                                         ("POST", "/bs-000000000000/close", {}), ("GET", "/bs-zz", None),
                                         ("POST", f"/{a}/say/x", {"text": "x"})):
                got = r.sessions(ident, method=method, suffix=suffix, body=body, kind=kind)
                if got.status != 404:
                    return Finding(FailureClass.BOUNDARY_LEAK,
                                   f"{who} reached item A's binding: {method} sessions{suffix} -> {got.status}",
                                   witness=_short(got.body), site=SITE)
        if json.loads(rec_path.read_text()).get("closed_ms") is not None:
            return Finding(FailureClass.BOUNDARY_LEAK, "another item's close call ended item A's session",
                           witness=_short(rec_path.read_text()), site=SITE)
        if (g := r.sessions("ia", method="GET", suffix=f"/{a}")).status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: the owning item cannot read its own binding",
                           witness=f"{g.status}", site=SITE)
        if rec_path.read_text() != before and json.loads(before).get("session_ids") == json.loads(rec_path.read_text()).get("session_ids"):
            return Finding(FailureClass.INVARIANT_FALSIFIED, "item A's binding record changed under refused calls",
                           witness="", site=SITE)
    return None


# ---- 3. two live, reuse by role ----

def two_live_reuse_by_role() -> Finding | None:
    with items_rig() as r:
        r.block("m1")
        if r.tap("m1").status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: tap refused", witness="", site=SITE)
        w0 = r.windows()
        s = lambda role, **kw: r.sessions("m1", body={"role": role} if role is not None else {}, **kw)  # noqa: E731
        x = s("x")
        if x.status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: the first session did not start",
                           witness=f"{x.status} {_short(x.body)}", site=SITE)
        bx = x.json()["binding"]
        again = s("x").json()
        if again.get("binding") != bx or again.get("reused") is not True:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "the same role did not reuse its live session",
                           witness=_short(again), site=SITE)
        y = s("y").json()
        if y.get("binding") in (None, bx) or y.get("reused"):
            return Finding(FailureClass.INVARIANT_FALSIFIED, "a different role was handed another role's session",
                           witness=f"x={bx} y={_short(y)}", site=SITE)
        by = y["binding"]
        if r.windows() != w0 + 2:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "two roles are not two windows",
                           witness=f"windows {w0}->{r.windows()}", site=SITE)
        z = s("z")
        if z.status != 409:
            return Finding(FailureClass.FAILED_OPEN, "a third live session was not refused with 409",
                           witness=f"{z.status} {_short(z.body)}", site=SITE)
        empty = s("")
        if empty.status != 409:
            return Finding(FailureClass.FAILED_OPEN, "the operator's own (empty) role got a third session",
                           witness=f"{empty.status} {_short(empty.body)}", site=SITE)
        if r.windows() != w0 + 2 or len(r.bindings()) != 2:
            return Finding(FailureClass.BOUNDARY_LEAK, "a refused third session left a window or a binding",
                           witness=f"windows {w0}->{r.windows()} bindings={r.bindings()}", site=SITE)
        if s("x").json().get("binding") != bx or s("y").json().get("binding") != by:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "a full item stopped reusing its live roles",
                           witness="", site=SITE)
        for role in ("X", "x" * 22, "../x", "x y", "1x", "x;y", "-x"):
            got = s(role)
            if got.status != 400:
                return Finding(FailureClass.FAILED_OPEN, f"role {role!r} was not refused with 400",
                               witness=f"{got.status} {_short(got.body)}", site=SITE)
        for role in (5, ["x"], {"a": 1}, True):
            got = r.sessions("m1", body={"role": role})
            if not 400 <= got.status < 500:
                return Finding(FailureClass.FAILED_OPEN, f"role {role!r} (not a string) answered {got.status}",
                               witness=_short(got.body), site=SITE)
        if r.windows() != w0 + 2:
            return Finding(FailureClass.BOUNDARY_LEAK, "a malformed role spawned a window", witness="", site=SITE)
        if r.sessions("m1", suffix=f"/{bx}/close").status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: close was not accepted", witness="", site=SITE)
        z2 = s("z")
        if z2.status != 200 or z2.json().get("binding") in (bx, by):
            return Finding(FailureClass.INVARIANT_FALSIFIED, "closing a session did not make room for a new role",
                           witness=f"{z2.status} {_short(z2.body)}", site=SITE)
        x2 = r.sessions("m1", body={"role": "x"})
        if x2.status == 200 and x2.json().get("binding") == bx:
            return Finding(FailureClass.INVARIANT_FALSIFIED, "a closed session was reused", witness=bx, site=SITE)
    return None


# ---- 4. directories ----

def dir_must_be_offered_or_registered_worktree() -> Finding | None:
    with items_rig() as r:
        wt = r.worktrees
        reg_a, reg_b = wt / "reg-a", wt / "reg-b"
        git(r.alpha, "worktree", "add", "-q", "-b", "qe-a", str(reg_a))
        git(r.beta, "worktree", "add", "-q", "-b", "qe-b", str(reg_b))
        gone = wt / "gone"
        git(r.alpha, "worktree", "add", "-q", "-b", "qe-gone", str(gone))
        git(r.alpha, "worktree", "remove", "--force", str(gone))
        plain = wt / "plain"
        plain.mkdir()
        forged = wt / "forged"
        forged.mkdir()
        (forged / ".git").write_text(f"gitdir: {r.alpha}/.git/worktrees/reg-a\n")
        clone = wt / "clone"
        git(wt, "clone", "-q", str(r.alpha), str(clone))
        outside = wt.parent / "outside"
        outside.mkdir()
        link = wt / "link"
        link.symlink_to(outside)
        sub = reg_a / "sub"
        sub.mkdir()
        slug_a = "qe-rig/alpha"
        good = [("an offered checkout by path", {"path": str(r.alpha)}),
                ("a registered worktree of an offered checkout", {"worktree_of": slug_a, "path": str(reg_a)}),
                ("an offered checkout by repository", {"repo": slug_a})]
        bad = [
            ("a path outside every offered checkout", {"path": str(outside)}),
            ("the filesystem root", {"path": "/"}),
            ("the directory above the scan root", {"path": str(r.alpha / ".." / "..")}),
            ("a path that climbs out of one", {"path": str(r.alpha / ".." / ".." / "..")}),
            ("a registered worktree by path alone", {"path": str(reg_a)}),
            ("an unregistered directory named a worktree", {"worktree_of": slug_a, "path": str(plain)}),
            ("a directory with a forged .git file", {"worktree_of": slug_a, "path": str(forged)}),
            ("a clone of the checkout", {"worktree_of": slug_a, "path": str(clone)}),
            ("another repository's worktree", {"worktree_of": slug_a, "path": str(reg_b)}),
            ("a repository the console does not offer", {"worktree_of": "qe-rig/nowhere", "path": str(reg_a)}),
            ("a subdirectory of a registered worktree", {"worktree_of": slug_a, "path": str(sub)}),
            ("a worktree git no longer lists", {"worktree_of": slug_a, "path": str(gone)}),
            ("a symlink out of the worktree directory", {"worktree_of": slug_a, "path": str(link)}),
            ("a worktree with no path", {"worktree_of": slug_a}),
            ("a worktree with an empty path", {"worktree_of": slug_a, "path": ""}),
            ("a repository with no checkout", {"repo": "qe-rig/nowhere"}),
            ("no directory at all", {}),
            ("a path that is a list", {"path": [str(r.alpha)]}),
            ("a worktree_of that is a list", {"worktree_of": [slug_a], "path": str(reg_a)}),
            ("a worktree_of that is a number", {"worktree_of": 5, "path": str(reg_a)}),
        ]
        n = 0
        for label, d in good:
            n += 1
            ident = f"d{n}"
            r.block(ident, dir=d)
            r.tap(ident)
            got = r.sessions(ident, body={"role": "r"})
            if got.status != 200:
                return Finding(FailureClass.COLLAPSED_SENTINEL, f"control: {label} was refused",
                               witness=f"{got.status} {_short(got.body)}", site=SITE_DIR)
        windows0, bindings0 = r.windows(), r.bindings()
        for label, d in bad:
            n += 1
            ident = f"d{n}"
            r.block(ident, dir=d)
            r.tap(ident)
            got = r.sessions(ident, body={"role": "r"})
            if not 400 <= got.status < 500:
                return Finding(FailureClass.FAILED_OPEN if got.status == 200 else FailureClass.INVARIANT_FALSIFIED,
                               f"a block whose dir is {label} answered {got.status}, not a 4xx",
                               witness=_short(got.body), site=SITE_DIR)
        if r.windows() != windows0 or r.bindings() != bindings0:
            return Finding(FailureClass.BOUNDARY_LEAK, "a refused directory left a window or a binding",
                           witness=f"windows {windows0}->{r.windows()} new bindings="
                                   f"{sorted(set(r.bindings()) - set(bindings0))}", site=SITE_DIR)
        if not r.rig.alive():
            return Finding(FailureClass.FAILED_OPEN, "the console died under the directory sweep",
                           witness=r.rig.log_tail(300), site=SITE_DIR)
    return None


def dir_with_nul_is_refused() -> Finding | None:
    """A NUL in a block's `path` is a refusal, not an exception: `os.path.realpath` raises ValueError on it."""
    with items_rig() as r:
        reg = r.worktrees / "reg"
        git(r.alpha, "worktree", "add", "-q", "-b", "qe-nul", str(reg))
        r.block("n-ctl", dir={"path": str(r.alpha)})
        r.tap("n-ctl")
        ctl = r.sessions("n-ctl", body={"role": "r"})
        if ctl.status != 200:
            return Finding(FailureClass.COLLAPSED_SENTINEL, "control: an ordinary directory was refused, so a "
                           "refusal of a NUL reads nothing", witness=f"{ctl.status} {_short(ctl.body)}", site=SITE_DIR)
        rows = []
        for label, d in (("path", {"path": str(r.alpha) + "\x00/../.."}),
                         ("worktree path", {"worktree_of": "qe-rig/alpha", "path": str(reg) + "\x00"}),
                         ("repository", {"repo": "qe-rig/alpha\x00"})):
            ident = "n" + str(len(rows))
            r.block(ident, dir=d)
            r.tap(ident)
            got = r.sessions(ident, body={"role": "r"})
            rows.append(f"dir.{label}: {got.status} {_short(got.body, 120)}")
        if any(not x.split(":", 1)[1].strip().startswith("4") for x in rows):
            return Finding(FailureClass.FAILED_OPEN,
                           "a NUL in a block's dir answered a server error instead of a refusal",
                           witness="; ".join(rows), site=SITE_DIR)
    return None


_CLS = (FailureClass.FAILED_OPEN, FailureClass.BOUNDARY_LEAK, FailureClass.INVARIANT_FALSIFIED,
        FailureClass.COLLAPSED_SENTINEL, FailureClass.UNENFORCED_SIGNAL)
_SUB = (Substrate.NEEDS_TMUX,)

CASES = (
    Case(name="board-items-sessions-refuse-without-token-or-tap", tier=Tier.FAST, substrate=_SUB, classes=_CLS,
         run=refuse_without_token_or_tap,
         summary="a sessions call with no token, a wrong one, or an item whose tap has lapsed is 401 on every verb "
                 "and spawns nothing; the source's own calls never renew a tap"),
    Case(name="board-items-sessions-never-cross-items", tier=Tier.FAST, substrate=_SUB, classes=_CLS,
         run=never_cross_items,
         summary="a binding of another item (or of the same id under another kind) is 404 for status, say and "
                 "close, and the owning item's session stays open"),
    Case(name="board-items-sessions-at-most-two-live-reuse-only-by-role", tier=Tier.FAST, substrate=_SUB,
         classes=_CLS, run=two_live_reuse_by_role,
         summary="a third live session is refused and spawns nothing, a role never receives another role's "
                 "session, a malformed role is 400, and closing one makes room"),
    Case(name="board-items-sessions-dir-must-be-an-offered-checkout-or-its-worktree", tier=Tier.FAST,
         substrate=_SUB, classes=_CLS, run=dir_must_be_offered_or_registered_worktree,
         summary="a block's dir outside an offered checkout, or a worktree git does not list for one, is refused "
                 "with a 4xx before anything is spawned"),
    Case(name="board-items-sessions-dir-with-nul-is-refused", tier=Tier.FAST, substrate=_SUB, classes=_CLS,
         run=dir_with_nul_is_refused, issue=557, fixed=True,
         summary="a NUL byte in a block's dir.path is a 4xx refusal, never a server error"),
)
