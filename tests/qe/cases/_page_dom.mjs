// The console's own page, run in node over a small DOM, against a live console.
//
// Not a case. `console_read_earlier_items.py` runs it as
// `node _page_dom.mjs <base url> <window name> <marker regex>` and reads one JSON line.
//
// The HTML and every script it names are fetched from the console and run unmodified in
// one context; requests the page makes go to that console. Only the DOM is a stand-in:
// a tree with selectors, events and a geometry of ROW_PX per element, enough for "the
// reader is at the top" to be true or false. It draws no layout or CSS, so it answers
// "did this text reach the read view", never "can it be seen".
import vm from "node:vm";

const [base, windowName, markerSource] = process.argv.slice(2);
const ROW_PX = 40, VIEW_PX = 800;
const VOID = new Set("area base br col embed hr img input link meta source track wbr".split(" "));
const errors = [], requests = [], observers = new Set();
let inFlight = 0;

const decode = (s) => s.replace(/&(#x?[0-9a-f]+|\w+);/gi, (m, n) =>
  n[0] === "#" ? String.fromCodePoint(/^#x/i.test(n) ? parseInt(n.slice(2), 16) : +n.slice(1))
    : ({ amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: "\u00a0" })[n] ?? m);
const camel = (s) => s.replace(/-(\w)/g, (_, c) => c.toUpperCase());
const kebab = (s) => s.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());

class Target {
  listeners = [];
  addEventListener(type, fn, o) {
    const opts = typeof o === "object" && o ? o : { capture: !!o };
    if (fn) this.listeners.push({ type, fn, capture: !!opts.capture, once: !!opts.once });
  }
  removeEventListener(type, fn) {
    this.listeners = this.listeners.filter((l) => l.type !== type || l.fn !== fn);
  }
  dispatchEvent(e) {
    e.target ??= this;
    const path = [];
    for (let n = this; n; n = n.parentNode) path.push(n);
    if (path.at(-1) === document) path.push(win);
    const call = (n, capture) => {
      e.currentTarget = n;
      const own = n["on" + e.type];
      if (!capture && typeof own === "function") guard(() => own.call(n, e));
      for (const l of [...n.listeners]) {
        if (l.type !== e.type || l.capture !== capture || e.stopped) continue;
        if (l.once) n.removeEventListener(l.type, l.fn);
        guard(() => (typeof l.fn === "function" ? l.fn.call(n, e) : l.fn.handleEvent(e)));
      }
    };
    for (const n of [...path].reverse()) call(n, true);
    for (const n of e.bubbles ? path : path.slice(0, 1)) call(n, false);
    return !e.defaultPrevented;
  }
}

class Event {
  constructor(type, init = {}) {
    Object.assign(this, { bubbles: false, defaultPrevented: false, stopped: false,
                          timeStamp: Date.now() }, init, { type });
  }
  preventDefault() { this.defaultPrevented = true; }
  stopPropagation() { this.stopped = true; }
  stopImmediatePropagation() { this.stopped = true; }
}

function guard(fn) {
  try {
    const r = fn();
    if (r && typeof r.catch === "function") r.catch((e) => errors.push(String(e)));
  } catch (e) { errors.push(String((e && e.stack) || e).split("\n").slice(0, 2).join(" ")); }
}

class Node extends Target {
  static TEXT_NODE = 3; static ELEMENT_NODE = 1;
  childNodes = []; parentNode = null;
  get isConnected() { let n = this; while (n.parentNode) n = n.parentNode; return n === document; }
  get parentElement() { return this.parentNode instanceof Element ? this.parentNode : null; }
  get firstChild() { return this.childNodes[0] ?? null; }
  get lastChild() { return this.childNodes.at(-1) ?? null; }
  get children() { return this.childNodes.filter((n) => n instanceof Element); }
  get firstElementChild() { return this.children[0] ?? null; }
  get lastElementChild() { return this.children.at(-1) ?? null; }
  get childElementCount() { return this.children.length; }
  sibling(step, elements) {
    const all = this.parentNode ? (elements ? this.parentNode.children : this.parentNode.childNodes) : [];
    return all[all.indexOf(this) + step] ?? null;
  }
  get nextSibling() { return this.sibling(1); }
  get previousSibling() { return this.sibling(-1); }
  get nextElementSibling() { return this.sibling(1, true); }
  get previousElementSibling() { return this.sibling(-1, true); }
  remove() {
    if (!this.parentNode) return;
    const s = this.parentNode.childNodes;
    s.splice(s.indexOf(this), 1);
    this.parentNode = null;
  }
  insert(nodes, ref) {
    for (let n of nodes) {
      if (!(n instanceof Node)) n = new Text(String(n));
      for (const c of n instanceof Fragment ? [...n.childNodes] : [n]) {
        if (c === ref) continue;
        c.remove();
        const at = ref ? this.childNodes.indexOf(ref) : this.childNodes.length;
        this.childNodes.splice(at, 0, c);
        c.parentNode = this;
      }
    }
  }
  append(...n) { this.insert(n, null); }
  prepend(...n) { this.insert(n, this.firstChild); }
  appendChild(n) { this.insert([n], null); return n; }
  insertBefore(n, ref) { this.insert([n], ref); return n; }
  removeChild(n) { n.remove(); return n; }
  before(...n) { this.parentNode?.insert(n, this); }
  after(...n) { this.parentNode?.insert(n, this.nextSibling); }
  replaceWith(...n) { this.before(...n); this.remove(); }
  replaceChildren(...n) { for (const c of [...this.childNodes]) c.remove(); this.append(...n); }
  contains(n) { for (; n; n = n.parentNode) if (n === this) return true; return false; }
  get textContent() { return this.childNodes.map((n) => n.textContent).join(""); }
  set textContent(v) { this.replaceChildren(...(v == null || v === "" ? [] : [new Text(String(v))])); }
  *walk() { for (const c of this.children) { yield c; yield* c.walk(); } }
  querySelectorAll(sel) { return [...this.walk()].filter((e) => matches(e, sel, this)); }
  querySelector(sel) {
    for (const e of this.walk()) if (matches(e, sel, this)) return e;
    return null;
  }
}

class Text extends Node {
  nodeType = 3;
  constructor(data) { super(); this.data = data; }
  get textContent() { return this.data; }
  set textContent(v) { this.data = String(v); }
  cloneNode() { return new Text(this.data); }
}
class Fragment extends Node { nodeType = 11; }

class Element extends Node {
  nodeType = 1; attrs = new Map(); value = ""; checked = false; top = 0; scrollLeft = 0;
  constructor(tag) {
    super();
    this.localName = tag.toLowerCase();
    this.tagName = this.nodeName = tag.toUpperCase();
    const el = this, vars = new Map();
    this.style = new Proxy({
      setProperty: (k, v) => void vars.set(k, String(v)),
      removeProperty: (k) => void vars.delete(k),
      getPropertyValue: (k) => vars.get(k) ?? "",
    }, { get: (t, k) => t[k] ?? vars.get(k) ?? "", set: (_, k, v) => (vars.set(k, String(v)), true) });
    this.dataset = new Proxy({}, {
      get: (_, k) => typeof k === "string" ? el.attrs.get("data-" + kebab(k)) : undefined,
      set: (_, k, v) => (el.attrs.set("data-" + kebab(k), String(v)), true),
      has: (_, k) => el.attrs.has("data-" + kebab(k)),
      deleteProperty: (_, k) => (el.attrs.delete("data-" + kebab(k)), true),
      ownKeys: () => [...el.attrs.keys()].filter((k) => k.startsWith("data-")).map((k) => camel(k.slice(5))),
      getOwnPropertyDescriptor: () => ({ enumerable: true, configurable: true }),
    });
    const names = () => el.className.split(/\s+/).filter(Boolean);
    const write = (l) => { el.className = [...new Set(l)].join(" "); };
    this.classList = {
      add: (...c) => write([...names(), ...c]),
      remove: (...c) => write(names().filter((n) => !c.includes(n))),
      contains: (c) => names().includes(c),
      toggle(c, on = !names().includes(c)) { on ? this.add(c) : this.remove(c); return on; },
    };
  }
  getAttribute(k) { return this.attrs.get(k) ?? null; }
  setAttribute(k, v) { this.attrs.set(k, String(v)); if (k === "value") this.value = String(v); }
  removeAttribute(k) { this.attrs.delete(k); }
  hasAttribute(k) { return this.attrs.has(k); }
  toggleAttribute(k, on = !this.attrs.has(k)) { on ? this.attrs.set(k, "") : this.attrs.delete(k); return on; }
  matches(sel) { return matches(this, sel, null); }
  closest(sel) { for (let n = this; n instanceof Element; n = n.parentNode) if (n.matches(sel)) return n; return null; }
  get innerText() { return this.textContent; }
  set innerText(v) { this.textContent = v; }
  get innerHTML() { return this.textContent; }
  set innerHTML(v) { this.replaceChildren(); parse(String(v), this); }
  insertAdjacentElement(where, n) {
    ({ beforebegin: () => this.before(n), afterbegin: () => this.prepend(n),
       beforeend: () => this.append(n), afterend: () => this.after(n) })[where.toLowerCase()]();
    return n;
  }
  insertAdjacentHTML(where, html) {
    const f = new Fragment();
    parse(html, f);
    this.insertAdjacentElement(where, f);
  }
  cloneNode(deep) {
    const c = new Element(this.localName);
    for (const [k, v] of this.attrs) c.attrs.set(k, v);
    if (deep) for (const n of this.childNodes) c.append(n.cloneNode(true));
    return c;
  }
  click() { if (!this.disabled) this.dispatchEvent(new Event("click", { bubbles: true })); }
  focus() { document.activeElement = this; }
  blur() { document.activeElement = document.body; }
  setSelectionRange() {} setPointerCapture() {} releasePointerCapture() {}
  // Geometry: one ROW_PX per element, stacked in tree order, in a VIEW_PX window.
  get clientHeight() { return VIEW_PX; }
  get clientWidth() { return 430; }
  get offsetWidth() { return 430; }
  get offsetHeight() { return this.shown ? ROW_PX * (1 + [...this.walk()].length) : 0; }
  get scrollHeight() { return Math.max(VIEW_PX, ROW_PX * [...this.walk()].length); }
  get scrollTop() { return Math.min(this.top, this.scrollHeight - VIEW_PX); }
  set scrollTop(v) {
    const was = this.scrollTop;
    this.top = Math.max(0, Math.min(+v || 0, this.scrollHeight - VIEW_PX));
    if (this.top !== was) setTimeout(() => this.dispatchEvent(new Event("scroll")), 0);
  }
  scrollTo(x, y) { this.scrollTop = typeof x === "object" ? x.top : y; }
  scrollBy(x, y) { this.scrollTop += typeof x === "object" ? x.top : y; }
  scrollIntoView() {}
  get offsetTop() { return this.parentElement ? ROW_PX * [...this.parentElement.walk()].indexOf(this) : 0; }
  get shown() { for (let n = this; n instanceof Element; n = n.parentNode) if (n.hidden) return false; return this.isConnected; }
  get offsetParent() { return this.shown ? this.parentElement : null; }
  getBoundingClientRect() {
    let top = 0;
    for (let n = this; n.parentElement; n = n.parentElement) top += n.offsetTop - n.parentElement.scrollTop;
    const height = this.offsetHeight;
    return { top, y: top, left: 0, x: 0, width: 430, right: 430, height, bottom: top + height };
  }
  getClientRects() { return this.shown ? [this.getBoundingClientRect()] : []; }
}
for (const k of ["hidden", "disabled", "open"])
  Object.defineProperty(Element.prototype, k, {
    get() { return this.attrs.has(k); }, set(v) { this.toggleAttribute(k, !!v); } });
for (const [k, a] of [["id", "id"], ["className", "class"], ["title", "title"], ["type", "type"],
                      ["href", "href"], ["src", "src"], ["placeholder", "placeholder"]])
  Object.defineProperty(Element.prototype, k, {
    get() { return this.attrs.get(a) ?? ""; }, set(v) { this.attrs.set(a, String(v)); } });

// Compound selectors joined by descendant or child combinators, and comma lists.
function matches(el, selector, scope) {
  return selector.split(/,(?![^(]*\))/).some((one) => {
    const parts = one.trim().replace(/\s*>\s*/g, " >").split(/\s+/);
    const step = (n, i) => {
      const child = parts[i][0] === ">";
      if (!compound(n, child ? parts[i].slice(1) : parts[i], scope)) return false;
      if (i === 0) return !child;
      for (let p = n.parentNode; p instanceof Element; p = p.parentNode) {
        if (step(p, i - 1)) return true;
        if (child) return false;
      }
      return false;
    };
    return step(el, parts.length - 1);
  });
}
function compound(el, sel, scope) {
  const token = /^(?:([\w-]+|\*)|\.([\w-]+)|#([\w-]+)|\[([\w-]+)(?:([~^$*|]?=)["']?([^\]"']*)["']?)?\]|:not\(([^)]*)\)|:([\w-]+))/;
  for (let m; sel; sel = sel.slice(m[0].length)) {
    if (!(m = token.exec(sel))) throw new Error("selector not supported here: " + sel);
    const [, tag, cls, id, attr, op, val, not, pseudo] = m;
    if (tag && tag !== "*" && tag.toLowerCase() !== el.localName) return false;
    if (cls && !el.classList.contains(cls)) return false;
    if (id && el.id !== id) return false;
    if (attr) {
      const v = el.getAttribute(attr);
      if (v === null) return false;
      if (op && !({ "=": v === val, "^=": v.startsWith(val), "$=": v.endsWith(val),
                    "*=": v.includes(val), "~=": v.split(/\s+/).includes(val) })[op]) return false;
    }
    if (not !== undefined && matches(el, not, scope)) return false;
    if (pseudo && !({ scope: el === scope, "first-child": !el.previousElementSibling,
                      "last-child": !el.nextElementSibling })[pseudo]) return false;
  }
  return true;
}

function parse(html, root) {
  const re = /<!--[\s\S]*?-->|<!\w[^>]*>|<\/([\w-]+)\s*>|<([\w-]+)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?|\s*\/)*)\s*>|[^<]+|</g;
  let at = root;
  for (let m; (m = re.exec(html));) {
    const [all, close, open, attrs] = m;
    if (close) {
      let n = at;
      while (n !== root && n.localName !== close.toLowerCase()) n = n.parentNode;
      if (n !== root) at = n.parentNode;
    } else if (open) {
      const el = new Element(open);
      for (const a of attrs.matchAll(/([^\s=\/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g))
        el.setAttribute(a[1], decode(a[2] ?? a[3] ?? a[4] ?? ""));
      at.append(el);
      if (["script", "style"].includes(el.localName)) {
        const end = html.indexOf("</" + el.localName, re.lastIndex);
        el.append(new Text(html.slice(re.lastIndex, end)));
        re.lastIndex = html.indexOf(">", end) + 1;
      } else if (!VOID.has(el.localName)) at = el;
    } else if (!all.startsWith("<!")) at.append(new Text(decode(all)));
  }
}

const document = new Node();
const win = new Target();
const page = await (await fetch(base + "/")).text();
parse(page, document);
const root = document.querySelector("html");
Object.assign(document, {
  documentElement: root, scrollingElement: root, body: document.querySelector("body"),
  head: document.querySelector("head"), activeElement: null, hidden: false,
  visibilityState: "visible", title: "", readyState: "complete", fullscreenElement: null,
  createElement: (t) => new Element(t), createElementNS: (_, t) => new Element(t),
  createTextNode: (t) => new Text(String(t)), createDocumentFragment: () => new Fragment(),
  getElementById: (id) => document.querySelector("#" + id),
});

class IntersectionObserver {
  constructor(fn) { this.fn = fn; this.seen = new Set(); observers.add(this); }
  observe(el) { this.seen.add(el); }
  unobserve(el) { this.seen.delete(el); }
  disconnect() { this.seen.clear(); observers.delete(this); }
  takeRecords() { return []; }
}
class ResizeObserver { observe() {} unobserve() {} disconnect() {} }

const store = () => {
  const m = new Map();
  return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => void m.set(k, String(v)),
           removeItem: (k) => void m.delete(k) };
};
const url = new URL(base + "/");
const timer = (set) => (fn, ms, ...a) => set(() => guard(() => fn(...a)), ms);
Object.assign(win, {
  document, console: { log() {}, info() {}, debug() {}, warn() {}, error: (...a) => errors.push(a.join(" ")) },
  location: { href: url.href, origin: url.origin, host: url.host, hostname: url.hostname,
              protocol: url.protocol, pathname: "/", search: "", hash: "", reload() {}, replace() {} },
  history: { state: null, length: 1, back() {}, go() {}, pushState(s) { this.state = s; },
             replaceState(s) { this.state = s; } },
  navigator: { userAgent: "qe", standalone: false, onLine: true, maxTouchPoints: 1 },
  localStorage: store(), sessionStorage: store(), innerHeight: VIEW_PX, innerWidth: 430,
  devicePixelRatio: 1, scrollY: 0,
  matchMedia: () => Object.assign(new Target(), { matches: false }),
  getSelection: () => null, getComputedStyle: () => ({ getPropertyValue: () => "" }),
  requestAnimationFrame: (fn) => setTimeout(() => guard(() => fn(Date.now())), 0),
  cancelAnimationFrame: clearTimeout, requestIdleCallback: (fn) => setTimeout(() => guard(fn), 0),
  setTimeout: timer(setTimeout), setInterval: timer(setInterval), clearTimeout, clearInterval,
  queueMicrotask, performance, URL, URLSearchParams, AbortController, TextEncoder, TextDecoder,
  Blob, FormData, structuredClone, Node, Element, HTMLElement: Element, Event, CustomEvent: Event,
  IntersectionObserver, ResizeObserver, scrollTo() {}, scrollBy() {}, alert() {}, confirm: () => false,
  async fetch(u, o) {
    requests.push(String(u));
    inFlight++;
    try {
      const r = await fetch(new URL(u, base + "/"), o);
      const body = await r.arrayBuffer();
      return new Response([204, 304].includes(r.status) ? null : body,
                          { status: r.status, headers: r.headers });
    } finally { inFlight--; }
  },
});
win.window = win.self = win.globalThis = win;
win.parent = win.top = win;
for (const k of ["addEventListener", "removeEventListener", "dispatchEvent"]) win[k] = win[k].bind(win);
process.on("unhandledRejection", (e) => errors.push(String(e)));

const ctx = vm.createContext(win);
for (const s of document.querySelectorAll("script")) {
  const code = s.src ? await (await fetch(new URL(s.src, base + "/"))).text() : s.textContent;
  vm.runInContext(code, ctx, { filename: s.src || "inline" });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const read = document.getElementById("read"), pane = document.getElementById("screen-wrap");
const marker = new RegExp(markerSource, "g");
const drawn = () => [...new Set(read.textContent.match(marker) ?? [])].sort();
async function until(test, ms) {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(50)) if (test()) return true;
  return !!test();
}

// The reader asks for what is above: scroll to the top of the feed, however the page
// listens for it, and press every control in the pane that is not part of an item.
function askForEarlier() {
  for (const el of [read, pane, root]) {
    el.scrollTop = 0;
    el.dispatchEvent(new Event("wheel", { bubbles: true, deltaY: -VIEW_PX }));
    el.dispatchEvent(new Event("scroll"));
  }
  document.dispatchEvent(new Event("scroll", { bubbles: true }));
  for (const o of observers) {
    const entries = [...o.seen].filter((el) => pane.contains(el) && el.shown).map((target) => ({
      target, isIntersecting: true, intersectionRatio: 1, boundingClientRect: target.getBoundingClientRect() }));
    if (entries.length) guard(() => o.fn(entries, o));
  }
  for (const el of [...pane.walk()]) {
    const control = ["button", "a", "summary"].includes(el.localName)
      || el.listeners.some((l) => l.type === "click");
    if (control && el !== read && el.shown && !el.closest(".rd, .wl")) el.click();
  }
}

const out = { opened: false, cold: [], reached: [], asked: [], jumped: [], errors };
const row = () => document.querySelectorAll(".srow").find((r) => r.textContent.includes(windowName));
if (await until(row, 10000)) {
  row().click();
  if (read.hidden) document.getElementById("view-toggle").click();
  out.opened = await until(() => drawn().length, 10000);
  await until(() => !inFlight, 3000);
  out.cold = drawn();
  const from = requests.length;
  // Until two asks in a row draw nothing new. Each waits longer than the page's own poll.
  for (let idle = 0, had = out.cold.length; idle < 2;) {
    askForEarlier();
    await until(() => drawn().length > had, 2500);
    const now = drawn().length;
    idle = now > had ? 0 : idle + 1;
    had = now;
  }
  out.reached = drawn();
  out.asked = requests.slice(from).filter((u) => u.includes("api/read?") && !/[?&]since=[1-9]/.test(u));
  // The control: the page's own jump to a known item, which does load older ones.
  if (vm.runInContext('typeof jumpToCall === "function" && activeIdx !== null', ctx)) {
    await vm.runInContext("jumpToCall(activeIdx, 1)", ctx);
    out.jumped = drawn();
  }
}
process.stdout.write(JSON.stringify(out) + "\n", () => process.exit(0));
