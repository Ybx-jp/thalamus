"""What the console hides is gone, and what the wait banner says is about the window shown.

Two properties of the session view, judged in Chromium on the real page, where both
shipped defects were visible and no static read of the stylesheet or the script was.

**1. An element whose `hidden` is set takes no space.** The UA's `[hidden] { display:
none }` loses to any author rule that sets `display`, so a class that declares one keeps
its element laid out while the script believes it is gone. The read view did this and
shipped: `.read` sets `display: flex`, and switching back to the terminal drew the pane
with the whole read view still beneath it. The hygiene case visits the read view but
never leaves it, which is how that got past it. This case walks roster, an opened row,
the read view, **back to the terminal**, the infra sheet and the spawn sheet, and at
each stop asks the DOM — not the stylesheet — for every `[hidden]` element that still
has a layout box (`getClientRects().length > 0`). An element inside a hidden ancestor
has none, so only the element whose own rule overrides `hidden` is named. It covers
what a declaration scan cannot: elements the script creates or hides later, and a rule
that wins by specificity rather than by class.

*Positive control*, on every run: back in the terminal view the case deletes the
`.read[hidden]` rule from the live stylesheet through the CSSOM and asks again; the read
view must be named. A run whose control is not named is collapsed, not green.

**2. The read view's wait banner speaks only for the window on screen.** It says "this
session is waiting on you" when the window's `blocked` is true, the session's own status
reduced on the server, and says nothing otherwise. The banner is one element shared by
every window, so the claim belongs to whichever window was rendered last unless every
render path sets it. The case serves `/api/panes` with `blocked: true` on one window and
`/api/read` as an empty, available transcript for it, and as `{available: false,
reason: "shell"}` for a second window; it waits for the banner on the first, opens the
second in the read view, and asserts the banner is hidden once the shell note is drawn.
It then returns to the first, clears `blocked` to `false` and to `null` in turn, and
asserts the banner goes each time. The two responses are rewritten in the browser
(`page.route`) over the rig's real ones, so only the two facts under test are supplied;
the page, the server and every other route are the shipped ones. Every wait in that
half is a Playwright wait: sync Playwright services a route only inside one of its own
calls, so a `time.sleep` would stall the routed polls and read a frozen page.

*Denominator*: the banner was visible on the blocked window before the switch, and the
shell window's own note was drawn before the banner is read — a hidden banner on a view
that never rendered is not a pass.
"""

from __future__ import annotations

import json
import time

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import add_windows, browser, collapsed, finding, wait_count
from ._console_rig import console_rig

#: Every `[hidden]` element that still has a layout box. A descendant of a hidden
#: element has none, so this names only an element whose own rule overrides `hidden`.
_LAID_OUT_HIDDEN = """() => [...document.querySelectorAll('[hidden]')]
  .filter((e) => e.getClientRects().length > 0)
  .map((e) => (e.id ? '#' + e.id : e.tagName.toLowerCase())
              + (e.className && typeof e.className === 'string'
                 ? '.' + e.className.trim().split(/\\s+/).join('.') : ''))"""

#: The positive control: remove the read view's `[hidden]` rule from the live sheet.
_DROP_READ_HIDDEN_RULE = """() => {
  let n = 0;
  for (const s of document.styleSheets) {
    let rules;
    try { rules = s.cssRules; } catch (e) { continue; }
    for (let i = rules.length - 1; i >= 0; i--) {
      if (rules[i].selectorText === '.read[hidden]') { s.deleteRule(i); n++; }
    }
  }
  return n;
}"""

_BANNER_SHOWN = "() => { const b = document.getElementById('read-wait');" \
                " return !!b && !b.hidden && b.getClientRects().length > 0; }"


def _open_row(page, name: str) -> None:
    # The header's logo is drawn on the roster too, inert there; only a session view
    # has a way back to press.
    if page.evaluate("document.body.dataset.view") == "session":
        page.click("#roster-btn")
    page.locator(".srow", has_text=name).first.click()
    page.wait_for_selector("#composer", state="visible", timeout=5000)


def _hidden_case() -> Finding | None:
    with console_rig() as rig:
        add_windows(rig, ("w-one",))
        with browser(rig.base) as (page, _watch):
            page.goto(rig.base + "/", wait_until="load")
            offenders: dict[str, list[str]] = {}

            def look(stop: str) -> None:
                time.sleep(0.8)
                found = page.evaluate(_LAID_OUT_HIDDEN)
                if found:
                    offenders[stop] = found

            if wait_count(page, ".srow", 2) < 2:
                return collapsed("the roster drew no rows, so the walk never reached a "
                                 "session view", f"body={page.inner_text('body')[:200]!r}")
            look("roster")
            _open_row(page, "w-one")
            look("opened-row")
            page.click("#view-toggle")
            page.wait_for_selector("#read", state="visible", timeout=5000)
            look("read-view")
            page.click("#view-toggle")
            page.wait_for_selector("#screen", state="visible", timeout=5000)
            look("terminal-after-read")
            page.click("#roster-btn")
            page.click("#admin-btn")
            page.wait_for_selector("#admin", state="visible", timeout=5000)
            look("admin-sheet")
            page.click("#admin-x")
            look("admin-closed")
            page.click("#spawn-btn")
            page.wait_for_selector("#spawn", state="visible", timeout=5000)
            look("spawn-sheet")
            page.click("#spawn-x")
            look("spawn-closed")

            # The control, on the stop where the shipped defect lived.
            _open_row(page, "w-one")
            page.click("#view-toggle")
            page.wait_for_selector("#read", state="visible", timeout=5000)
            page.click("#view-toggle")
            page.wait_for_selector("#screen", state="visible", timeout=5000)
            dropped = page.evaluate(_DROP_READ_HIDDEN_RULE)
            control = page.evaluate(_LAID_OUT_HIDDEN)
            # On a tree without the rule nothing is removed and the read view is named
            # all the same; the control fails only when it is not named.
            if not any(o.startswith("#read.") for o in control):
                return collapsed(
                    "with `.read[hidden]` removed from the live stylesheet the read view "
                    "was not named, so a clean walk says nothing about hidden elements",
                    f"rules removed={dropped}; named under the control={control}")

    if offenders:
        return finding(
            FailureClass.INVARIANT_FALSIFIED,
            "an element the console has set `hidden` is still laid out, because a rule "
            "that sets its `display` outranks the UA's `[hidden]`",
            "; ".join(f"at {stop}: {found}" for stop, found in offenders.items()))
    return None


def _banner_case() -> Finding | None:
    with console_rig() as rig:
        add_windows(rig, ("w-blocked", "w-shell"))
        blocked: dict[str, object] = {"w-blocked": True}
        names: dict[int, str] = {}

        def on_panes(route) -> None:
            resp = route.fetch()
            data = resp.json()
            for w in data.get("windows", []):
                names[w["index"]] = w["name"]
                if w["name"] in blocked:
                    w["observed"] = blocked[w["name"]] is not None
                    w["blocked"] = blocked[w["name"]]
            route.fulfill(response=resp, body=json.dumps(data),
                          headers={**resp.headers, "content-type": "application/json"})

        def on_read(route) -> None:
            q = route.request.url.split("?", 1)[1] if "?" in route.request.url else ""
            idx = next((int(v) for k, v in (p.split("=", 1) for p in q.split("&") if "=" in p)
                        if k == "index" and v.isdigit()), None)
            name = names.get(idx, "")
            if name == "w-blocked":
                body = {"available": True, "session_id": "s-blocked", "seq": 0,
                        "items": [], "media_count": 0, "permission_mode_read": "ok"}
            elif name == "w-shell":
                body = {"available": False, "reason": "shell",
                        "permission_mode_read": "shell"}
            else:
                return route.continue_()
            route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

        with browser(rig.base) as (page, _watch):
            page.route("**/api/panes*", on_panes)
            page.route("**/api/read?*", on_read)
            page.goto(rig.base + "/", wait_until="load")
            if wait_count(page, ".srow", 3) < 3:
                return collapsed("the roster drew no rows, so no read view was reached",
                                 f"body={page.inner_text('body')[:200]!r}")
            _open_row(page, "w-blocked")
            page.click("#view-toggle")
            page.wait_for_selector("#read", state="visible", timeout=5000)
            try:
                page.wait_for_function(_BANNER_SHOWN, timeout=6000)
            except Exception:  # noqa: BLE001 — a timeout is the collapsed denominator
                return collapsed(
                    "the wait banner never showed on a window served `blocked: true`, so "
                    "its absence elsewhere says nothing",
                    f"#read-wait={page.locator('#read-wait').evaluate('e => e.outerHTML')!r}")
            said = page.inner_text("#read-wait")

            _open_row(page, "w-shell")
            try:
                page.wait_for_function(
                    "() => /a shell, not a session/.test("
                    "document.getElementById('read').textContent)", timeout=6000)
            except Exception:  # noqa: BLE001
                return collapsed("the shell window's read note was never drawn, so the "
                                 "banner was read on a view that had not rendered",
                                 f"#read={page.inner_text('#read')[:200]!r}")
            # Two of the client's polls. `wait_for_timeout`, never `time.sleep`: sync
            # Playwright runs route handlers only inside its own calls, so a sleep
            # stalls every routed poll and the page stops changing.
            page.wait_for_timeout(2 * 1200)
            if page.evaluate(_BANNER_SHOWN):
                return finding(
                    FailureClass.INVARIANT_FALSIFIED,
                    "the read view's wait banner stays up after switching to a window "
                    "whose transcript is not available, so it claims a shell (or an "
                    "unresolved window) is waiting on the operator",
                    f"on w-blocked (blocked=true) it said {said!r}; on w-shell "
                    f"(available=false, reason=shell) it still says "
                    f"{page.inner_text('#read-wait')!r} two polls after the shell note "
                    "was drawn — renderRead's `st.reason` branch returns before the "
                    "banner is set")
                page.unroute_all(behavior="ignoreErrors")

            for value in (False, None):
                _open_row(page, "w-blocked")
                page.wait_for_function(_BANNER_SHOWN, timeout=6000)
                blocked["w-blocked"] = value
                page.wait_for_timeout(3 * 1200)
                if page.evaluate(_BANNER_SHOWN):
                    return finding(
                        FailureClass.INVARIANT_FALSIFIED,
                        "the read view's wait banner stays up after the window's "
                        "`blocked` clears",
                        f"blocked={value!r} for three polls; banner still says "
                        f"{page.inner_text('#read-wait')!r}")
                blocked["w-blocked"] = True
            page.unroute_all(behavior="ignoreErrors")
    return None


HIDDEN = Case(
    name="browser-console-hidden-elements-take-no-space",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="across roster, opened row, read view, terminal after read, admin and spawn "
            "sheets: no element with `hidden` set keeps a layout box",
    run=_hidden_case,
)

BANNER = Case(
    name="browser-console-wait-banner-speaks-only-for-the-window-shown",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="the read view's wait banner shows on a blocked window, is gone on a window "
            "whose transcript is unavailable, and is gone when `blocked` clears",
    run=_banner_case,
)

CASES = (HIDDEN, BANNER)
