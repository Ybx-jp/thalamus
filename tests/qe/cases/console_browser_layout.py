"""The console's layout at phone widths, under the lengths real data reaches.

Every case here drives the shipped page in Chromium at 360, 390 and 412 px (the common
Android widths) on a `console_rig`. Two of the facts the page renders are rewritten in the
browser (`page.route`) over the rig's real responses: what `/api/panes` says about each
window (`blocked`, `jobs`) and what `/api/read` and `/api/media` return for a window.
Everything else is the shipped page and server. The lengths are the ones the operator's
own console already carries — expert names such as `career-evidence` and
`eval-methodology`, a three-digit media count, Penpot links that differ only in their
query — so a case that passes says the layout holds at those lengths, not at a
fixture's.

The properties, one case each:

1. **The page is never wider than the screen.** At each width, over roster, an opened
   row in term and read view, the media sheet and the admin and spawn sheets, with
   board, jobs and `media 999` all in the header and a short viewport standing in for
   the keyboard (the page declares `interactive-widget=resizes-content`, so on Android
   the keyboard shrinks the layout viewport): `documentElement.scrollWidth <= width`.
   This is the shipped header defect, where board, jobs and media made the header
   466 px on a 412 px screen and the phone panned and zoomed the whole page. *Control*:
   a 600 px element pushed into the header must be named.
2. **The held keys are on screen without scrolling.** The key row scrolls sideways
   with its scrollbar hidden and nothing marking that it does, so a control past its
   right edge is one nobody can see is there. The row holds the read/term toggle, tab
   and ⏎ at its right edge, and the case asserts each is inside the row's box at rest
   and is the element drawn at its own centre. ⌃C is the last scrolling key, reached by
   scrolling (the operator's placement: it is rarely wanted). With the row scrolled to
   its end, ⌃C must be inside the box and not covered by the held group. *Denominator*:
   at 1280 px nothing in the row is past its edge.
3. **Distinct names stay distinct after truncation.** Two elements of the same kind
   whose full texts differ must not show the same visible text. The visible text of an
   ellipsized element is measured, not estimated: the longest prefix whose rendered
   width, plus the ellipsis, fits its box. Driven on the roster with three `career-*`
   windows marked `needs you` and on the media sheet with two Penpot links that differ
   after the 100th character. *Denominator*: at 1280 px the roster names are distinct.
   A name must also still read as one string: at 1280 px, where every rig name fits,
   each roster name's rendered text (`innerText`, what find-in-page and a copy see)
   must equal the name. A name split into block-level pieces reads as two lines there,
   and the browser's find no longer matches it.
4. **Targets are at least 24 px, or spaced as if they were** (WCAG 2.2 SC 2.5.8, the
   minimum): a target under 24 px fails when a 24 px circle on its centre reaches
   another target. Links inside running text are exempt under the SC's inline
   exception and are not counted, and neither is a target a tap at its centre does not
   reach (one under an open sheet). Driven on roster, an opened row and the admin,
   spawn and media sheets.
5. **No text is cut without an ellipsis.** An element that clips its own text
   (`overflow: hidden` or `clip`) while the text is wider than its box, and whose
   `text-overflow` is not `ellipsis`, shows a cut word with nothing saying it is cut.
   The composer's placeholder is checked the same way: a placeholder that needs two
   lines in a one-line box is cut.
"""

from __future__ import annotations

import json

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_browser import add_windows, browser, collapsed, finding, wait_count
from ._console_rig import console_rig

WIDTHS = (360, 390, 412)
NAMES = ("career-evidence", "career-presence", "career-market", "eval-methodology")
BLOCKED = {"career-evidence", "career-presence", "career-market"}
PENPOT = ("https://penpot.example.com/#/workspace?team-id=00000000-0000-4000-8000-"
          "000000000001&file-id=00000000-0000-4000-8000-000000000002&page-id=")
LINKS = (PENPOT + "aaaa", PENPOT + "bbbb")

_PROSE = ("The header holds board, jobs and media at once, and a long path such as "
          "~/code/thalamus/packages/thalamus-console/src/thalamus_console/static/"
          "style.css sits in the prose without a break.")


def _read_body(index: int) -> dict:
    return {"available": True, "session_id": f"s-{index}", "seq": 2, "media_count": 999,
            "permission_mode_read": "ok", "items": [
                {"kind": "user", "text": "Show me the layout at 360.", "sidechain": False,
                 "turn": 1, "id": 1, "seq": 1},
                {"kind": "prose", "text": _PROSE, "sidechain": False, "turn": 1,
                 "id": 2, "seq": 2}]}


def _media_body() -> dict:
    items = [{"m": 10 + k, "type": "link", "word": "link", "name": url, "short": url,
              "size": None, "state": "ok", "turn": 3, "item": 2, "jump": True,
              "ts": "2026-11-29T19:00:00Z"} for k, url in enumerate(LINKS)]
    return {"session_id": "s-media", "items": items}


def _install(page) -> None:
    def panes(route) -> None:
        resp = route.fetch()
        data = resp.json()
        data["jobs"] = True
        for w in data.get("windows", []):
            if w.get("name") in BLOCKED:
                w.update(observed=True, blocked=True, blocked_since=1795960000)
        route.fulfill(response=resp, body=json.dumps(data))

    def read(route) -> None:
        q = dict(p.split("=", 1) for p in route.request.url.split("?", 1)[1].split("&")
                 if "=" in p)
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps(_read_body(int(q.get("index", "0") or 0))))

    page.route("**/api/panes*", panes)
    page.route("**/api/read?*", read)
    page.route("**/api/media?*", lambda r: r.fulfill(
        status=200, content_type="application/json", body=json.dumps(_media_body())))


def _open_row(page, name: str) -> None:
    # The header's logo is drawn on the roster too, inert there; only a session view
    # has a way back to press.
    if page.evaluate("document.body.dataset.view") == "session":
        page.click("#roster-btn")
    page.locator(".srow", has_text=name).first.click()
    page.wait_for_selector("#composer", state="visible", timeout=5000)
    page.wait_for_timeout(600)


def _read_view(page) -> None:
    if (page.inner_text("#view-toggle") or "").strip() == "read":
        page.click("#view-toggle")
    page.wait_for_selector("#read", state="visible", timeout=5000)
    page.wait_for_timeout(900)


def _sheet(page, opener: str, closer: str, fn) -> None:
    # The header's logo is drawn on the roster too, inert there; only a session view
    # has a way back to press.
    if page.evaluate("document.body.dataset.view") == "session":
        page.click("#roster-btn")
    page.click(opener)
    page.wait_for_timeout(600)
    fn()
    page.click(closer)
    page.wait_for_timeout(300)


def _media(page, fn) -> None:
    page.evaluate("openMediaList(activeIdx)")
    page.wait_for_timeout(900)
    fn()
    page.click("#media-x")
    page.wait_for_timeout(300)


def _stops(page, fn) -> None:
    """Call `fn(stop)` at every stop the layout cases visit, at the current viewport."""
    page.goto(page.url.split("#")[0], wait_until="load")
    page.wait_for_selector(".srow", timeout=8000)
    page.wait_for_timeout(1300)
    fn("roster")
    _sheet(page, "#admin-btn", "#admin-x", lambda: fn("admin"))
    _sheet(page, "#spawn-btn", "#spawn-x", lambda: fn("spawn"))
    _open_row(page, "eval-methodology")
    if (page.inner_text("#view-toggle") or "").strip() != "read":
        page.click("#view-toggle")
        page.wait_for_timeout(500)
    fn("term")
    _read_view(page)
    fn("read")
    _media(page, lambda: fn("media"))
    page.click("#view-toggle")
    page.wait_for_timeout(300)


def _with_page(width: int, height: int, body):
    with console_rig() as rig:
        add_windows(rig, NAMES)
        with browser(rig.base, viewport={"width": width, "height": height}) as (page, _w):
            _install(page)
            page.goto(rig.base + "/", wait_until="load")
            if wait_count(page, ".srow", len(NAMES) + 1) < len(NAMES) + 1:
                return collapsed("the roster did not draw the rig's windows, so no layout "
                                 "was measured", f"body={page.inner_text('body')[:200]!r}")
            out = body(page)
            page.unroute_all(behavior="ignoreErrors")
            return out


# --- 1. never wider than the screen ------------------------------------------------

_DOC_W = "() => Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)"
_WIDEST = """(W) => [...document.querySelectorAll('body *')].filter((e) => {
  const r = e.getBoundingClientRect(); return r.width > 0 && r.right > W + 1; })
  .filter((e, _, all) => !all.some((o) => o !== e && o.contains(e)))
  .slice(0, 3).map((e) => (e.id ? '#' + e.id : e.tagName.toLowerCase() + '.' + e.className)
    + ' right=' + Math.round(e.getBoundingClientRect().right))"""


def _never_wider() -> Finding | None:
    wide: list[str] = []
    seen = 0

    def run(page):
        nonlocal seen
        for w in WIDTHS:
            for h in (800, 420):
                page.set_viewport_size({"width": w, "height": h})

                def stop(name, w=w, h=h):
                    nonlocal seen
                    seen += 1
                    doc = page.evaluate(_DOC_W)
                    if doc > w:
                        wide.append(f"{w}x{h} {name}: page {doc} px > {w} "
                                    f"({'; '.join(page.evaluate(_WIDEST, w))})")
                _stops(page, stop)
        # The control: an element wider than the screen must be seen.
        page.set_viewport_size({"width": 360, "height": 800})
        page.evaluate("() => { const d = document.createElement('div'); d.id = 'qe-wide';"
                      " d.style.cssText = 'width:600px;height:4px;flex:none';"
                      " document.querySelector('header').appendChild(d); }")
        return page.evaluate(_DOC_W)

    control = _with_page(360, 800, run)
    if isinstance(control, Finding):
        return control
    if control <= 360:
        return collapsed("a 600 px element in the header did not widen the page, so a "
                         "narrow measurement says nothing", f"scrollWidth={control}")
    if wide:
        return finding(FailureClass.INVARIANT_FALSIFIED,
                       "the console page is wider than the phone screen, so the phone pans "
                       "and zooms the whole page out",
                       f"{len(wide)} of {seen} stops: " + " | ".join(wide[:6]))
    return None


# --- 2. view controls on screen ------------------------------------------------------

#: Held at the row's right edge, on screen at rest at every width.
HELD = ('#view-toggle', '[data-key="tab"]', '[data-key="enter"]')
#: The last scrolling key, reached by scrolling the row to its end.
LAST = '[data-key="ctrl-c"]'

#: Where each key is, at rest and with the row scrolled to its end. A key counts as
#: shown when it is inside the row's box and is the element drawn at its own centre.
_KEYS = """([held, last]) => { const row = document.querySelector('.keyrow');
  const at = (sel) => { const b = row.getBoundingClientRect(); const e = row.querySelector(sel);
    if (!e) return {sel, missing: true};
    const r = e.getBoundingClientRect(); const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const top = document.elementFromPoint(cx, cy);
    return {sel, text: e.innerText.trim(), left: Math.round(r.left), right: Math.round(r.right),
            inside: r.left >= b.left - 1 && r.right <= b.right + 1,
            drawn: !!top && (top === e || e.contains(top)),
            over: top && top !== e && !e.contains(top) ? (top.innerText || top.className || top.tagName).trim().slice(0, 20) : null}; };
  row.scrollLeft = 0;
  const b = row.getBoundingClientRect();
  const rest = {rowRight: Math.round(b.right), scrollW: row.scrollWidth, clientW: row.clientWidth,
                held: held.map(at),
                off: [...row.querySelectorAll('button')].filter((c) => c.innerText.trim() && c.getBoundingClientRect().right > b.right + 1)
                       .map((c) => c.innerText.trim())};
  row.scrollLeft = row.scrollWidth;
  const end = at(last);
  row.scrollLeft = 0;
  return {...rest, last: end}; }"""


def _view_controls() -> Finding | None:
    def run(page):
        out = {}
        for w in (*WIDTHS, 1280):
            page.set_viewport_size({"width": w, "height": 800})
            page.goto(page.url.split("#")[0], wait_until="load")
            page.wait_for_selector(".srow", timeout=8000)
            _open_row(page, "eval-methodology")
            out[w] = page.evaluate(_KEYS, [list(HELD), LAST])
        return out

    got = _with_page(412, 800, run)
    if isinstance(got, Finding):
        return got
    desk = got[1280]
    missing = [k["sel"] for r in got.values() for k in (*r["held"], r["last"]) if k.get("missing")]
    if missing:
        return collapsed("a key the case measures is not in the key row",
                         ", ".join(sorted(set(missing))))
    if desk["off"]:
        return collapsed("even at 1280 px the key row hides controls, so the row was not "
                         "measured as laid out", json.dumps(desk))
    bad = []
    for w, r in got.items():
        hidden = [f"{k['text']} at {k['left']}-{k['right']}"
                  + (f" under {k['over']!r}" if k["inside"] and not k["drawn"] else "")
                  for k in r["held"] if not (k["inside"] and k["drawn"])]
        if hidden:
            bad.append(f"{w} px at rest: {', '.join(hidden)} (row ends {r['rowRight']}; row "
                       f"{r['scrollW']} px wide in a {r['clientW']} px box, scrollbar hidden)")
        e = r["last"]
        if not (e["inside"] and e["drawn"]):
            bad.append(f"{w} px scrolled to the end: {e['text']} at {e['left']}-{e['right']}"
                       + (f" under {e['over']!r}" if e["over"] else "")
                       + f" (row ends {r['rowRight']})")
    if bad:
        return finding(FailureClass.INVARIANT_FALSIFIED,
                       "a held key (read/term, tab, ⏎) is off screen at rest, or ⌃C is not "
                       "reachable by scrolling the key row to its end",
                       " | ".join(bad))
    return None


# --- 3. distinct names stay distinct ----------------------------------------------------

#: The visible text of each ellipsized element of a kind, measured with a clone that
#: carries the element's font: the longest prefix that fits beside an ellipsis.
_VISIBLE = """(sel) => [...document.querySelectorAll(sel)].filter((e) => e.getClientRects().length).map((e) => {
  const full = e.textContent.trim();
  if (e.scrollWidth <= e.clientWidth + 1) return [full, full];
  const cs = getComputedStyle(e), m = document.createElement('span');
  m.style.cssText = `position:absolute;visibility:hidden;white-space:pre;font:${cs.font};letter-spacing:${cs.letterSpacing}`;
  document.body.appendChild(m);
  const width = (t) => { m.textContent = t; return m.getBoundingClientRect().width; };
  const room = e.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - width('…');
  let n = 0; while (n < full.length && width(full.slice(0, n + 1)) <= room) n++;
  m.remove(); return [full, full.slice(0, n) + '…']; })"""


def _collisions(pairs: list[list[str]]) -> list[str]:
    by_visible: dict[str, set[str]] = {}
    for full, visible in pairs:
        by_visible.setdefault(visible, set()).add(full)
    return [f"{sorted(fulls)} all show {visible!r}" for visible, fulls in by_visible.items()
            if len(fulls) > 1]


def _distinct() -> Finding | None:
    def run(page):
        out = {}
        for w in (*WIDTHS, 1280):
            page.set_viewport_size({"width": w, "height": 800})
            page.goto(page.url.split("#")[0], wait_until="load")
            page.wait_for_selector(".srow", timeout=8000)
            page.wait_for_timeout(1300)
            roster = _collisions(page.evaluate(_VISIBLE, ".srow-name"))
            if w == 1280:
                broken = page.evaluate("""() => [...document.querySelectorAll('.srow-name')]
                  .filter((e) => e.innerText !== e.textContent.trim())
                  .map((e) => [e.textContent.trim(), e.innerText])""")
                roster += [f"{full!r} reads as {shown!r}" for full, shown in broken]
            _open_row(page, "eval-methodology")
            _read_view(page)
            page.evaluate("openMediaList(activeIdx)")
            page.wait_for_timeout(900)
            names = page.evaluate("""() => [...document.querySelectorAll('#media-body *')]
              .filter((e) => e.children.length === 0 && e.textContent.trim().startsWith('penpot.example.com'))
              .map((e) => e.className)""")
            media = _collisions(page.evaluate(_VISIBLE, "#media-body ." + names[0].split()[0])) \
                if names else ["no link row was drawn"]
            out[w] = (roster, media)
        return out

    got = _with_page(412, 800, run)
    if isinstance(got, Finding):
        return got
    unreadable = [c for c in got[1280][0] if " reads as " in c]
    if unreadable:
        return finding(FailureClass.INVARIANT_FALSIFIED,
                       "a roster name that fits no longer reads as one string, so find-in-page "
                       "misses it and a copy of it carries a line break",
                       "1280 px: " + " | ".join(unreadable))
    if got[1280][0]:
        return collapsed("roster names collide even at 1280 px, so the narrow result is not "
                         "about width", json.dumps(got[1280]))
    if any("no link row" in m for _, (_, media) in got.items() for m in media):
        return collapsed("the media sheet drew no link row, so link names were not measured",
                         json.dumps(got))
    bad = []
    for w in WIDTHS:
        roster, media = got[w]
        bad += [f"{w} px roster (needs you): {c}" for c in roster]
        bad += [f"{w} px media links: {c}" for c in media]
    if bad:
        return finding(FailureClass.INVARIANT_FALSIFIED,
                       "two different names render the same visible text after truncation, "
                       "so the operator cannot tell which session or link a row is",
                       " | ".join(bad))
    return None


# --- 4. targets ---------------------------------------------------------------------

_TARGETS = """() => {
  const vis = (e) => e.checkVisibility && e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}) && e.getBoundingClientRect().width > 0;
  const inline = (e) => e.matches('a') && e.closest('p, li, pre, .prose, .read, #screen');
  // A target under an open sheet cannot be pressed; count only what a tap reaches.
  const reachable = (e) => { const r = e.getBoundingClientRect(); const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false;
    const h = document.elementFromPoint(x, y); return !!h && (h === e || e.contains(h)); };
  const ts = [...document.querySelectorAll("button, a[href], input:not([type=hidden]):not([type=file]), select, textarea, [role=button]")]
    .filter((e) => vis(e) && !inline(e) && !e.disabled && !e.closest('label') && reachable(e));
  const rs = ts.map((e) => e.getBoundingClientRect());
  return ts.map((e, i) => { const r = rs[i]; if (r.width >= 24 && r.height >= 24) return null;
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const hit = ts.find((o, j) => j !== i && Math.hypot(Math.max(rs[j].left - cx, 0, cx - rs[j].right), Math.max(rs[j].top - cy, 0, cy - rs[j].bottom)) < 12);
    return hit ? `${e.id ? '#' + e.id : e.tagName.toLowerCase()} "${(e.innerText || e.getAttribute('aria-label') || '').trim().slice(0, 16)}" ${Math.round(r.width)}x${Math.round(r.height)} (reaches ${hit.id ? '#' + hit.id : hit.tagName.toLowerCase()})` : null; })
    .filter(Boolean); }"""


def _targets() -> Finding | None:
    small: dict[str, set[str]] = {}

    def run(page):
        for w in WIDTHS:
            page.set_viewport_size({"width": w, "height": 800})
            _stops(page, lambda stop, w=w: [small.setdefault(t, set()).add(f"{w}:{stop}")
                                            for t in page.evaluate(_TARGETS)])

    got = _with_page(412, 800, run)
    if isinstance(got, Finding):
        return got
    if small:
        return finding(FailureClass.INVARIANT_FALSIFIED,
                       "targets under 24 px whose 24 px circle reaches a neighbouring target "
                       "(WCAG 2.2 SC 2.5.8)",
                       " | ".join(f"{t} at {', '.join(sorted(where)[:3])}"
                                  for t, where in sorted(small.items())))
    return None


# --- 5. no text cut without an ellipsis -------------------------------------------------

_CUT = """() => [...document.querySelectorAll('body *')].filter((e) => {
  if (!e.checkVisibility || !e.checkVisibility()) return false;
  const cs = getComputedStyle(e);
  if (![cs.overflowX, cs.overflow].some((v) => v === 'hidden' || v === 'clip')) return false;
  if (![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) return false;
  // A box collapsed to nothing shows nothing; that is absence, not a cut word.
  return e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 1 && cs.textOverflow !== 'ellipsis'; })
  .map((e) => `${e.id ? '#' + e.id : e.tagName.toLowerCase() + '.' + e.className.split(' ')[0]} "${e.textContent.trim().slice(0, 20)}" text ${e.scrollWidth} px in ${e.clientWidth} px`)"""

_PLACEHOLDER = """() => { const m = document.getElementById('msg'); const cs = getComputedStyle(m);
  const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.2;
  const p = document.createElement('div');
  p.style.cssText = `position:absolute;visibility:hidden;white-space:pre-wrap;overflow-wrap:anywhere;width:${m.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)}px;font:${cs.font};letter-spacing:${cs.letterSpacing}`;
  p.textContent = m.placeholder; document.body.appendChild(p); const need = Math.round(p.scrollHeight / lh); p.remove();
  const room = Math.max(1, Math.floor((m.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom)) / lh + 0.01));
  return need > room ? `#msg placeholder ${JSON.stringify(m.placeholder)} needs ${need} lines in a ${room}-line box` : null; }"""


def _cut_text() -> Finding | None:
    cut: dict[str, set[str]] = {}

    def run(page):
        for w in WIDTHS:
            page.set_viewport_size({"width": w, "height": 800})

            def stop(name, w=w):
                found = page.evaluate(_CUT)
                if name == "term":
                    ph = page.evaluate(_PLACEHOLDER)
                    if ph:
                        found.append(ph)
                for t in found:
                    cut.setdefault(t, set()).add(f"{w}:{name}")
            _stops(page, stop)

    got = _with_page(412, 800, run)
    if isinstance(got, Finding):
        return got
    if cut:
        return finding(FailureClass.INVARIANT_FALSIFIED,
                       "text is clipped mid-word with no ellipsis to say it was cut",
                       " | ".join(f"{t} at {', '.join(sorted(w)[:3])}" for t, w in sorted(cut.items())))
    return None


def _case(name: str, summary: str, run, issue: int = 0, fixed: bool = False) -> Case:
    return Case(name=name, tier=Tier.BROWSER,
                substrate=(Substrate.NEEDS_TMUX, Substrate.NEEDS_PLAYWRIGHT),
                classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
                summary=summary, run=run, issue=issue, fixed=fixed)


CASES = (
    _case("browser-console-page-never-wider-than-the-screen",
          "at 360/390/412 px, with and without the keyboard, over roster, term, read, media, "
          "admin and spawn, with board, jobs and media 999 in the header: the page is no "
          "wider than the screen", _never_wider),
    _case("browser-console-view-controls-on-screen-at-phone-widths",
          "at 360/390/412 px the key row's read/term toggle, tab and ⏎ are on screen at rest, "
          "and ⌃C is on screen with the row scrolled to its end",
          _view_controls, issue=455, fixed=True),
    _case("browser-console-distinct-names-stay-distinct-when-truncated",
          "at 360/390/412 px no two different roster names (blocked rows) or media link "
          "names show the same visible text", _distinct, issue=456, fixed=True),
    _case("browser-console-targets-meet-24px-or-spacing",
          "at 360/390/412 px every non-inline target is 24 px or spaced as if it were "
          "(WCAG 2.2 SC 2.5.8)", _targets),
    _case("browser-console-no-text-cut-without-an-ellipsis",
          "at 360/390/412 px no element clips its own text without an ellipsis, and the "
          "composer placeholder fits its box", _cut_text, issue=457, fixed=True),
)
