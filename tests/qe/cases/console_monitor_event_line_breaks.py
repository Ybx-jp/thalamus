"""The read view must draw each line of a Monitor event on a line of its own.

A Monitor event arrives as a `<task-notification>` whose `<event>` may run to several
lines (a log excerpt, a table, a list of matches). `voices.notice` returns it apart from
the description and `renderNotice` in `static/app.js` draws it in an inset under it. When
the element holding it has a `white-space` that collapses newlines, the lines run together
into one paragraph.

The case takes the whole path without a browser: a transcript record through
`transcript.Feed`, the item through the shipped scripts under node on a small DOM, and
the resulting tree through the `white-space` and `display` the shipped `style.css` gives
each element. It asserts only the outcome, that every event line is drawn and no drawn
line holds two of them. It does not judge whether the event is folded or shown, nor the
look of either.

**Controls.** The same lines pasted into the operator's own prompt take the same path
and are drawn on three lines, so the path can show kept breaks. The same lines in a plain
`<div>` measure as one line, so the measure can show lost ones.

**Shown capable of going red.** Put a copy of `packages/thalamus-console/src` from
`11a90c06~1`, the tree before the fix for #591, first on `PYTHONPATH`. The case fails with
`event 'alpha 1\\nbeta 2\\ngamma 3' drawn as one line 'CI log: alpha 1 beta 2 gamma 3'`.

**What the measure leaves out.** Rules inside at-rules, and selectors using anything but
tags, ids, classes, attributes, `:not()` and the descendant and child combinators.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path

from ..model import Case, FailureClass, Finding, Substrate, Tier

_SITE = "packages/thalamus-console/src/thalamus_console/static/app.js::renderNotice"
_LINES = ("alpha 1", "beta 2", "gamma 3")
_EVENT = "\n".join(_LINES)

_NOTICE = ("<task-notification>\n<task-id>m1</task-id>\n"
           '<summary>Monitor event: "CI log"</summary>\n'
           f"<event>{_EVENT}</event>\n</task-notification>")
_PASTE = f'look:\n<pasted_content id="p1">\n{_EVENT}\n</pasted_content id="p1">'

# Runs the page's scripts whole, so a helper or a constant a change adds is there too.
# Elements the script creates are real enough to serialize; the rest of the page is a
# stub that accepts anything, and timers and requests never fire.
_DRIVER = r"""
const fs = require("fs"), vm = require("vm");
const stub = new Proxy(function () {}, {
  get: (_, k) => k === Symbol.toPrimitive ? () => ""
    : k === Symbol.iterator ? () => [][Symbol.iterator]()
    : k === "then" ? undefined : k === "length" ? 0 : stub,
  set: () => true, apply: () => stub, construct: () => stub, has: () => true,
});
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
  .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const VOID = new Set(["br", "hr", "img", "input", "wbr"]);
class Txt { constructor(t) { this.t = String(t); } get outerHTML() { return esc(this.t); }
  get textContent() { return this.t; } }
class Raw extends Txt { get outerHTML() { return this.t; } }
class El {
  constructor(tag) {
    this.tag = tag.toLowerCase(); this.kids = []; this.attrs = {}; this.dataset = {};
    this.className = ""; this.hidden = false; const css = this.css = {};
    this.style = new Proxy({}, {
      get: (_, k) => k === "setProperty" ? (n, v) => { css[n] = v; }
        : k === "removeProperty" ? (n) => { delete css[n]; } : css[k] || "",
      set: (_, k, v) => {
        if (k === "cssText") css[""] = v;
        else css[k.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())] = v;
        return true;
      } });
    const names = () => this.className.split(/\s+/).filter(Boolean);
    this.classList = {
      add: (...c) => { this.className = [...new Set([...names(), ...c])].join(" "); },
      remove: (...c) => { this.className = names().filter((n) => !c.includes(n)).join(" "); },
      contains: (c) => names().includes(c),
      toggle: (c, on = !names().includes(c)) => {
        this.classList[on ? "add" : "remove"](c); return on; } };
  }
  append(...n) { for (const k of n) {
    if (k instanceof El && k.tag === "#fragment") this.kids.push(...k.kids);
    else this.kids.push(k instanceof El || k instanceof Txt ? k : new Txt(k)); } }
  prepend(...n) { const old = this.kids; this.kids = []; this.append(...n); this.kids.push(...old); }
  appendChild(n) { this.append(n); return n; }
  replaceChildren(...n) { this.kids = []; this.append(...n); }
  set textContent(t) { this.kids = t === "" || t == null ? [] : [new Txt(t)]; }
  get textContent() { return this.kids.map((k) => k.textContent).join(""); }
  set innerText(t) { this.kids = []; String(t).split("\n").forEach((s, i) => {
    if (i) this.append(new El("br")); this.append(s); }); }
  set innerHTML(h) { this.kids = [new Raw(h)]; }
  get innerHTML() { return this.kids.map((k) => k.outerHTML).join(""); }
  setAttribute(k, v) { if (k === "class") this.className = String(v); else this.attrs[k] = v; }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener() {} removeEventListener() {} remove() {}
  querySelector() { return stub; } querySelectorAll() { return []; } closest() { return null; }
  get outerHTML() {
    const a = { ...this.attrs };
    if (this.id) a.id = this.id;
    if (this.className) a.class = this.className;
    if (this.hidden) a.hidden = "";
    for (const [k, v] of Object.entries(this.dataset))
      a["data-" + k.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())] = v;
    const css = Object.entries(this.css).map(([k, v]) => k ? `${k}: ${v}` : v).join("; ");
    if (css) a.style = css;
    const open = Object.entries(a).map(([k, v]) => ` ${k}="${esc(v)}"`).join("");
    return VOID.has(this.tag) ? `<${this.tag}${open}>`
      : `<${this.tag}${open}>${this.innerHTML}</${this.tag}>`;
  }
}
const document = new Proxy({
  createElement: (t) => new El(t), createTextNode: (t) => new Txt(t),
  createDocumentFragment: () => new El("#fragment"),
  querySelectorAll: () => [],
}, { get: (t, k) => k in t ? t[k] : stub, set: () => true });
const never = () => new Promise(() => {});
const ctx = {
  document, console: { log() {}, warn() {}, error() {}, info() {}, debug() {} },
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  location: { search: "", hash: "", pathname: "/", href: "http://localhost/",
              origin: "http://localhost", host: "localhost" },
  navigator: { userAgent: "" }, history: stub, URL, URLSearchParams, AbortController,
  matchMedia: () => ({ matches: false, addEventListener() {} }),
  addEventListener() {}, removeEventListener() {}, fetch: never,
  setTimeout: () => 0, setInterval: () => 0, clearTimeout() {}, clearInterval() {},
  requestAnimationFrame: () => 0, cancelAnimationFrame() {}, getComputedStyle: () => stub,
  innerWidth: 430, innerHeight: 932, devicePixelRatio: 1,
};
ctx.window = ctx.self = ctx;
vm.createContext(ctx);
const { scripts, items } = JSON.parse(fs.readFileSync(0, "utf8"));
let boot = "";
for (const p of scripts) {
  try { vm.runInContext(fs.readFileSync(p, "utf8"), ctx, { filename: p.split("/").pop() }); }
  catch (e) { boot += `${p.split("/").pop()}: ${e}; `; }
}
process.on("unhandledRejection", () => {});
const drawn = items.map((it) => {
  try {
    ctx.__it = it;
    return { html: vm.runInContext(
      "{ const n = readItemNode(0, __it); updateReadNode(n, __it); n.outerHTML }", ctx) };
  } catch (e) { return { error: `${e}` + (boot ? ` (page scripts: ${boot})` : "") }; }
});
process.stdout.write(JSON.stringify(drawn), () => process.exit(0));
"""

# ---- the drawn tree, and the lines it puts on the screen ----

_BLOCK = {"div", "p", "ul", "ol", "li", "pre", "blockquote", "table", "tr", "h1", "h2",
          "h3", "h4", "h5", "h6", "hr", "section", "details", "summary"}
_VOID = {"br", "hr", "img", "input", "wbr"}


class _Node:
    def __init__(self, tag: str, attrs: dict[str, str], parent: _Node | None) -> None:
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.classes = set(attrs.get("class", "").split())
        self.kids: list[_Node | str] = []


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        # The element the feed is drawn in, for rules written under it.
        self.root = self.at = _Node("div", {"class": "read", "id": "read"}, None)

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, {k: v or "" for k, v in attrs}, self.at)
        self.at.kids.append(node)
        if tag not in _VOID:
            self.at = node

    def handle_endtag(self, tag):
        at: _Node | None = self.at
        while at is not None and at.tag != tag:
            at = at.parent
        if at is not None and at.parent is not None:
            self.at = at.parent

    def handle_data(self, data):
        self.at.kids.append(data)


_SIMPLE = re.compile(r"""(?P<not>:not\((?P<inner>[^()]*)\))|\#(?P<id>[\w-]+)|\.(?P<cls>[\w-]+)
    |\[(?P<attr>[\w-]+)(?:=["']?(?P<val>[^"'\]]*)["']?)?\]|(?P<tag>\*|[a-zA-Z][\w-]*)""", re.X)


def _compound(node: _Node, sel: str) -> tuple[int, int, int] | None:
    """The specificity of `sel` when it matches `node`; None when it does not, or when it
    uses something this does not read."""
    a = b = c = at = 0
    while at < len(sel):
        m = _SIMPLE.match(sel, at)
        if m is None:
            return None
        at = m.end()
        if m["not"]:
            if not _SIMPLE.match(m["inner"]) or _compound(node, m["inner"]) is not None:
                return None
            b += 1
        elif m["id"]:
            if node.attrs.get("id") != m["id"]:
                return None
            a += 1
        elif m["cls"]:
            if m["cls"] not in node.classes:
                return None
            b += 1
        elif m["attr"]:
            if m["attr"] not in node.attrs or m["val"] not in (None, node.attrs[m["attr"]]):
                return None
            b += 1
        elif m["tag"] != "*":
            if m["tag"].lower() != node.tag:
                return None
            c += 1
    return a, b, c


def _matches(node: _Node, parts: list[str]) -> tuple[int, int, int] | None:
    """`parts` is compounds and `>` in source order; the last one is `node`'s own."""
    own = _compound(node, parts[-1])
    if own is None or len(parts) == 1:
        return own
    child = parts[-2] == ">"
    rest = parts[:-2] if child else parts[:-1]
    up = node.parent
    while up is not None and rest:
        got = _matches(up, rest)
        if got is not None:
            return own[0] + got[0], own[1] + got[1], own[2] + got[2]
        if child:
            return None
        up = up.parent
    return None


_PROPS = ("white-space", "white-space-collapse", "display")


def _declared(body: str) -> dict[str, tuple[bool, str]]:
    out = {}
    for decl in body.split(";"):
        name, _, value = decl.partition(":")
        if name.strip().lower() in _PROPS and value.strip():
            important = "!important" in value
            out[name.strip().lower()] = (important, value.replace("!important", "").strip())
    return out


def _rules(css: str) -> list[tuple[list[str], dict[str, tuple[bool, str]]]]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"@[\w-]+[^{};]*(?:;|\{(?:[^{}]|\{[^{}]*\})*\})", "", css)
    rules = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        declared = _declared(body)
        if declared:
            for sel in selectors.split(","):
                rules.append((re.sub(r"\s*>\s*", " > ", sel.strip()).split(), declared))
    return rules


def _style(node: _Node, prop: str, rules: list) -> str | None:
    """What the stylesheet or the element's own `style` declares for `prop`."""
    best: tuple | None = None
    for order, (parts, declared) in enumerate(rules):
        if prop in declared and parts and (spec := _matches(node, parts)) is not None:
            important, value = declared[prop]
            if best is None or (important, 0, spec, order) >= best[0]:
                best = ((important, 0, spec, order), value)
    own = _declared(node.attrs.get("style", "")).get(prop)
    if own and (best is None or (own[0], 1) >= best[0][:2]):
        return own[1]
    return best[1] if best else None


def _keeps_breaks(node: _Node, inherited: bool, rules: list) -> bool:
    for prop in ("white-space-collapse", "white-space"):
        value = _style(node, prop, rules)
        if value is not None and value not in ("inherit", "unset"):
            return any(w in value.split() for w in (
                "pre", "pre-wrap", "pre-line", "break-spaces", "preserve", "preserve-breaks"))
    return True if node.tag in ("pre", "textarea") else inherited


def _drawn_lines(html: str, css: str) -> list[str]:
    """The lines `html` is broken into before any wrapping at the screen's edge."""
    tree = _Tree()
    tree.feed(html)
    tree.close()
    rules = _rules(css)
    out: list[str] = []

    def walk(node: _Node, inherited: bool, in_flex: bool) -> None:
        if node.tag == "br":
            out.append("\n")
            return
        keeps = _keeps_breaks(node, inherited, rules)
        display = _style(node, "display", rules) or ("block" if node.tag in _BLOCK else "inline")
        # A flex or grid container lays each child out as a box of its own.
        block = in_flex or not display.startswith(("inline", "contents", "none"))
        if block:
            out.append("\n")
        for kid in node.kids:
            if isinstance(kid, _Node):
                walk(kid, keeps, "flex" in display or "grid" in display)
            else:
                out.append(kid if keeps else re.sub(r"\s+", " ", kid))
        if block:
            out.append("\n")

    walk(tree.root, False, False)
    return [s for ln in "".join(out).split("\n") if (s := " ".join(ln.split()))]


def _apart(lines: list[str]) -> bool:
    """Every event line drawn, and no drawn line holding two of them."""
    held = [[e for e in _LINES if e in ln] for ln in lines]
    return {e for h in held for e in h} == set(_LINES) and all(len(h) < 2 for h in held)


# ---- the case ----


def _items() -> list[dict]:
    from thalamus_console import transcript as tr

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "t.jsonl"
        path.write_text("".join(
            json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n"
            for text in (_NOTICE, _PASTE)))
        feed = tr.Feed(session_id="s", path=path)
        feed.refresh()
        return list(feed.items)


def _control(summary: str, witness: str) -> Finding:
    return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL,
                   summary=f"control: {summary}", witness=witness, site=_SITE)


def run() -> Finding | None:
    import thalamus_console

    static = Path(thalamus_console.__file__).parent / "static"
    css = (static / "style.css").read_text(encoding="utf-8")

    items = _items()
    kinds = [i["kind"] for i in items]
    if kinds != ["notice", "user"]:
        return _control("the feed did not read a notice and a prompt", f"kinds={kinds}")

    proc = subprocess.run(
        ["node", "-e", _DRIVER], capture_output=True, text=True, timeout=60,
        input=json.dumps({"items": items, "scripts": [
            str(static / n) for n in ("markdown.js", "sheet.js", "app.js")]}))
    if proc.returncode != 0:
        return _control("the page's scripts did not run", proc.stderr.strip()[-300:])
    notice, paste = json.loads(proc.stdout)
    for what, got in (("notice", notice), ("paste", paste)):
        if "error" in got:
            return _control(f"the {what} row was not drawn", got["error"])

    pasted = _drawn_lines(paste["html"], css)
    if not _apart(pasted):
        return _control("a paste's lines were not measured apart", f"drawn {pasted}")
    plain = _drawn_lines(f"<div>{_EVENT}</div>", css)
    if plain != [" ".join(_LINES)]:
        return _control("collapsed lines were not measured as one", f"drawn {plain}")

    drawn = _drawn_lines(notice["html"], css)
    if _apart(drawn):
        return None
    if missing := [e for e in _LINES if not any(e in ln for ln in drawn)]:
        return Finding(
            failure_class=FailureClass.INVARIANT_FALSIFIED,
            summary="the read view leaves out lines of a Monitor event",
            witness=f"missing {missing}; drawn {drawn}", site=_SITE)
    run_on = next(ln for ln in drawn if sum(e in ln for e in _LINES) > 1)
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="the read view runs a Monitor event's lines together",
        witness=f"event {_EVENT!r} drawn as one line {run_on!r}",
        site=_SITE,
    )


CASE = Case(
    name="console-monitor-event-keeps-line-breaks",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_NODE,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="each line of a Monitor event is drawn on its own line in the read view",
    run=run,
    issue=591,
    fixed=True,
)
