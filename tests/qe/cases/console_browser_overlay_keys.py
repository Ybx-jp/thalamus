"""A key an open overlay handles is not also sent to the session.

On desktop the console forwards keystrokes to the open window's pane (`/api/key`,
`/api/send`), so the operator can type into a session without the composer. The media
sheet and the picture viewer take some keys for themselves: Esc closes, the arrows
step, space plays. A key the overlay acts on has to stop there. Esc in Claude Code
interrupts a running turn, and space lands in the session's input.

`media.js` says its overlay listener is "captured ahead of the pane passthrough". Both
listeners, though, are bubbling `keydown` listeners on `document`, and `index.html` loads
`app.js` (the passthrough) before `media.js`. Same-target listeners run in registration
order, so `stopImmediatePropagation()` in the overlay's listener comes after the key has
already been sent.

The case opens a window at 1280 px with no touch (the desktop path), opens the media
sheet and presses Esc, then opens the picture viewer and presses →, ← and Esc. Every
POST the page makes is recorded. A key fails the case when the overlay acted on it and a
`/api/key` or `/api/send` went out for the same press. Writes reach the rig's private
tmux server, whose windows are stand-in `cat`s.

*Denominator*: each overlay must actually have opened, and must have acted on its key
(the sheet closed, the viewer's position moved). *Control*: Esc with no overlay open
must reach `/api/key`, which shows the recorder sees the passthrough.
"""

from __future__ import annotations

import json

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import add_windows, browser, collapsed, finding, wait_count
from ._console_rig import console_rig

#: Three pictures in one turn, so the viewer has somewhere to step.
_MEDIA = {"session_id": "s-keys", "items": [
    {"m": 10 + k, "type": "picture", "word": "picture", "name": f"shot-{k}.png",
     "short": f"~/shot-{k}.png", "size": 1000, "state": "ok", "turn": 1, "item": 2,
     "jump": True, "ts": "2026-11-29T19:00:00Z", "width": 400, "height": 300}
    for k in range(3)]}

_READ = {"available": True, "session_id": "s-keys", "seq": 1, "media_count": 3,
         "permission_mode_read": "ok", "items": [
             {"kind": "prose", "text": "Three pictures.", "sidechain": False, "turn": 1,
              "id": 2, "seq": 1}]}


def run() -> Finding | None:
    with console_rig() as rig:
        add_windows(rig, ("w-keys",))
        with browser(rig.base, viewport={"width": 1280, "height": 900}) as (page, _w):
            posts: list[str] = []
            page.on("request", lambda r: r.method == "POST"
                    and posts.append(f"{r.url.rsplit('/api/', 1)[-1]} {r.post_data}"))
            page.route("**/api/media?*", lambda r: r.fulfill(
                status=200, content_type="application/json", body=json.dumps(_MEDIA)))
            page.route("**/api/read?*", lambda r: r.fulfill(
                status=200, content_type="application/json", body=json.dumps(_READ)))
            page.goto(rig.base + "/", wait_until="load")
            if wait_count(page, ".srow", 2) < 2:
                return collapsed("the roster drew no rows", page.inner_text("body")[:200])
            page.locator(".srow", has_text="w-keys").first.click()
            page.wait_for_selector("#composer", state="visible", timeout=5000)
            page.wait_for_timeout(800)
            page.evaluate("document.activeElement && document.activeElement.blur()")

            # Control: with nothing open, Esc is the pane's, and the recorder must see it.
            n = len(posts)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
            if not any(p.startswith("key ") for p in posts[n:]):
                return collapsed("Esc with no overlay open sent nothing to /api/key, so the "
                                 "recorder cannot see the passthrough", f"posts={posts[n:]}")

            leaks: list[str] = []
            page.evaluate("openMediaList(activeIdx)")
            page.wait_for_timeout(900)
            if page.evaluate("document.getElementById('media').hidden"):
                return collapsed("the media sheet did not open", "")
            n = len(posts)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
            if not page.evaluate("document.getElementById('media').hidden"):
                return collapsed("Esc did not close the media sheet, so the overlay never "
                                 "took the key", "")
            if posts[n:]:
                leaks.append(f"Esc closing the media sheet also sent {posts[n:]}")

            page.evaluate("openMediaList(activeIdx)")
            page.wait_for_timeout(900)
            rows = page.locator("#media-body .md-row", has_text="shot-0.png")
            if wait_count(page, "#media-body .md-row", 3) < 3:
                return collapsed("the media sheet did not draw the three pictures",
                                 page.inner_text("#media-body")[:300])
            rows.first.click()
            page.wait_for_timeout(900)
            if page.evaluate("document.getElementById('viewer').hidden"):
                return collapsed("the picture viewer did not open",
                                 page.inner_text("#media-body")[:200])
            for key in ("ArrowRight", "ArrowLeft"):
                before = page.inner_text("#viewer-pos")
                n = len(posts)
                page.keyboard.press(key)
                page.wait_for_timeout(500)
                after = page.inner_text("#viewer-pos")
                if after == before:
                    return collapsed(f"{key} did not step the viewer ({before!r}), so the "
                                     "overlay never took the key", "")
                if posts[n:]:
                    leaks.append(f"{key} stepping the viewer ({before} → {after}) also "
                                 f"sent {posts[n:]}")
            n = len(posts)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
            if posts[n:] and page.evaluate("document.getElementById('viewer').hidden"):
                leaks.append(f"Esc closing the viewer also sent {posts[n:]}")
            page.unroute_all(behavior="ignoreErrors")

    if leaks:
        return finding(FailureClass.INVARIANT_FALSIFIED,
                       "a key the media sheet or picture viewer acts on is also forwarded "
                       "to the session (Esc interrupts a running Claude Code turn)",
                       " | ".join(leaks))
    return None


CASE = Case(
    name="browser-console-overlay-keys-stay-in-the-overlay",
    tier=Tier.BROWSER,
    substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="on desktop, Esc on the media sheet and Esc/←/→ in the picture viewer act on "
            "the overlay and send nothing to /api/key or /api/send",
    run=run,
    issue=458,
    fixed=True,
)
