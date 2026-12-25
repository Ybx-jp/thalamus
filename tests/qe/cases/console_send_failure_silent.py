"""A send that fails must leave the operator something a send that worked does not.

`sendMessage` in the console's `app.js` has two ways out. A read-view send with text goes
through `sendEchoed`, which marks a failure and puts the text back in the composer. Every
other send (any send from the terminal view, and an attachment with no text from the read
view) goes through `post`, whose `catch` discards a request that never got an answer and
which never looks at the status of one that did. The composer is emptied either way.

The property is metamorphic, so it does not choose the repair: run the shipped
`sendMessage` twice from one state, once answered 200 and once failing, and compare all
the page could show: every write and call on an element, every call to a function outside
the send path, and the composer, tray and read state left at the end. If the two are
identical, nothing on the page can tell the operator the send failed. A notice, restored
text or a composer cleared only on success each make them differ. `poll` is not counted:
it redraws what the server holds, and the server holds nothing about a send it refused.

The functions are lifted out of the shipped source by `tests/js/harness.mjs` and run under
node. A name they use that is not lifted resolves to a recording stub, so a repair that
calls a new helper is seen without this file knowing the helper's name.

**Controls.** Each run must have made exactly one `api/send` request carrying the message,
so a send that never left is not read as silence. And the same comparison over the
read-view text send must find a difference for both failures, which shows the instrument
sees a reported failure where one exists.
"""

from __future__ import annotations

import json
import subprocess

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import REPO_ROOT, STATIC_DIR

_SITE = "packages/thalamus-console/src/thalamus_console/static/app.js::sendMessage"

_PROBE = r"""
import fs from "fs";
const [harness, appJs, mediaJs] = process.argv.slice(-3);
const { extractFunction } = await import(harness);
const app = fs.readFileSync(appJs, "utf8"), media = fs.readFileSync(mediaJs, "utf8");
const source = [
  ...["req", "post", "sendMessage", "sendEchoed"].map((n) => extractFunction(n, app)),
  ...["trayBusy", "takeTray"].map((n) => extractFunction(n, media)),
].join("\n");

const show = (v) => JSON.stringify(v, (k, x) => (typeof x === "function" ? "fn" : x));

async function send({ readMode, text, attach }, answer) {
  const log = [], sent = [];
  // Stands in for anything not lifted: records calls and writes, never throws.
  const stub = (name, own = {}) => new Proxy(function () {}, {
    get: (_, k) => (typeof k === "symbol" || k === "then" || k === "toJSON" ? undefined
      : k in own ? own[k] : (own[k] = stub(`${name}.${k}`))),
    set: (_, k, v) => { own[k] = v; log.push(`${name}.${String(k)}=${show(v)}`); return true; },
    apply: (_, __, args) => { log.push(`${name}(${args.map(show)})`); return stub(`${name}()`); },
  });
  const state = {};
  const msg = { value: text };
  const scope = {
    activeIdx: 3, readMode, REQ_TIMEOUT_MS: 1000,
    tray: attach ? [{ state: "ready", path: attach, url: "" }] : [],
    els: stub("els", { msg: stub("els.msg", msg) }),
    readStateFor: () => state,
    poll: () => {}, setTimeout: () => 0, clearTimeout: () => {},
    fetch: async (url, opts) => { sent.push({ url, body: JSON.parse(opts.body) }); return answer(); },
  };
  const world = new Proxy(scope, {
    has: (_, k) => typeof k === "string" && (k in scope || !(k in globalThis)),
    get: (_, k) => (typeof k === "symbol" ? undefined : k in scope ? scope[k] : (scope[k] = stub(k))),
  });
  // The lifted declarations sit inside the `with`, so their free names resolve in `world`.
  new Function("world", `with (world) { return (function () { ${source}\nreturn sendMessage; })(); }`)(world)();
  for (let i = 0; i < 50; i++) await new Promise((r) => setImmediate(r));
  for (const e of state.echoes || []) delete e.at; // a clock reading
  return { sent, seen: show({ log, composer: msg.value, tray: scope.tray, state }) };
}

const answers = {
  ok: () => new Response("{}", { status: 200 }),
  "HTTP 500": () => new Response("{}", { status: 500 }),
  "no answer": () => { throw new TypeError("fetch failed"); },
};
const sends = {
  "read view, text": { readMode: true, text: "QE237" },
  "terminal view, text": { readMode: false, text: "QE237" },
  "read view, attachment only": { readMode: true, text: "", attach: "QE237.png" },
};
const out = {};
for (const [name, s] of Object.entries(sends)) {
  const ok = await send(s, answers.ok);
  out[name] = {};
  for (const f of ["HTTP 500", "no answer"]) {
    const bad = await send(s, answers[f]);
    const left = [ok, bad].every((r) => r.sent.length === 1 && r.sent[0].url === "api/send"
      && show(r.sent[0].body).includes("QE237"));
    out[name][f] = { left, told: ok.seen !== bad.seen };
  }
}
console.log(JSON.stringify(out));
"""

_CONTROL = "read view, text"


def _collapsed(summary: str, witness: str) -> Finding:
    return Finding(failure_class=FailureClass.COLLAPSED_SENTINEL, summary=summary,
                   witness=witness, site=_SITE)


def run() -> Finding | None:
    try:
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", _PROBE, "--",
             (REPO_ROOT / "tests" / "js" / "harness.mjs").as_uri(),
             str(STATIC_DIR / "app.js"), str(STATIC_DIR / "media.js")],
            capture_output=True, text=True, timeout=60, check=False)
        got = json.loads(proc.stdout) if proc.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        return _collapsed("the node probe did not answer", f"{type(e).__name__}")
    if got is None:
        # The last line that names an error; node's trace around it carries paths.
        errors = [ln for ln in proc.stderr.splitlines() if "Error" in ln]
        return _collapsed("the node probe died", errors[-1] if errors else f"exit {proc.returncode}")

    unsent = [f"{s} / {f}" for s, fs in got.items() for f, r in fs.items() if not r["left"]]
    if unsent:
        return _collapsed("control: a send did not make exactly one api/send request",
                          "; ".join(unsent))
    blind = [f for f, r in got[_CONTROL].items() if not r["told"]]
    if blind:
        return _collapsed("control: a failed read-view text send looks like one that worked",
                          "; ".join(blind))

    silent = [f"{s} / {f}" for s, fs in got.items() for f, r in fs.items() if not r["told"]]
    if not silent:
        return None
    return Finding(
        failure_class=FailureClass.UNENFORCED_SIGNAL,
        summary="a failed send leaves the page exactly as a delivered one does",
        witness="failed sends identical to a 200: " + "; ".join(silent),
        site=_SITE,
    )


CASE = Case(
    name="console-send-failure-is-silent",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_NODE,),
    classes=(FailureClass.UNENFORCED_SIGNAL, FailureClass.COLLAPSED_SENTINEL),
    summary="a send that fails leaves the operator something a delivered one does not",
    run=run,
    issue=237,
)
