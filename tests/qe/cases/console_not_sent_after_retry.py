"""A message whose retry reached the session is not still marked "not sent".

`sendEchoed` (app.js) draws a prompt at the bottom of the read view at once, and a send that
fails leaves that echo marked `failed` and puts the text back into an empty composer. Sending
the same text again takes the failed copy down before it draws the new one. `settleEchoes`
(work.js) takes down the echo the transcript's turn matches and keeps every failed one, so a
failed copy left at the retry would stay "not sent" beside the turn that shows the message
arrived.

The case lifts both functions, and the `post` and `putBack` that `sendEchoed` calls, out of
the shipped source with `tests/js/harness.mjs` and runs them under node: a refused send, a poll, the retry from the restored composer, and a poll
carrying the retry's turn. No echo may be left, whether a fix drops the failed one at the
retry or at the turn.

**Controls.** A send that succeeds first time leaves no echo once its turn arrives, so the
settle step works. A refused send that is not retried is still there, marked failed, after a
poll, so the probe sees the marker and a console that never shows it does not pass.

**Shown red.** Delete the `st.echoes = (st.echoes || []).filter(...)` line from `sendEchoed`
and push onto `(st.echoes = st.echoes || [])` instead: the case reports one failed echo left
after the retry's turn, with both controls passing.
"""

from __future__ import annotations

import json
import subprocess

from ..model import Case, FailureClass, Finding, Substrate, Tier
from ._console_rig import REPO_ROOT, STATIC_DIR

_SITE = "packages/thalamus-console/src/thalamus_console/static/work.js::settleEchoes"
_TEXT = "run the tests"

_PROBE = """
import fs from "fs";
import { pathToFileURL } from "url";
const [harness, appPath, workPath, text] = process.argv.slice(1);
const { extractFunction, evaluate } = await import(pathToFileURL(harness));
const app = fs.readFileSync(appPath, "utf8"), work = fs.readFileSync(workPath, "utf8");
const ttl = /^const ECHO_TTL_S = .*$/m.exec(work);
if (!ttl) throw new Error("ECHO_TTL_S not found in work.js");
const source = [ttl[0], extractFunction("normText", work), extractFunction("settleEchoes", work),
                ...["post", "putBack", "sendEchoed"].map((n) => extractFunction(n, app))].join("\\n");

function page() {
  const st = { queued: [] }, els = { msg: { value: "" } };
  let ok = true;
  const { sendEchoed, settleEchoes } = evaluate(source, ["sendEchoed", "settleEchoes"], {
    readStateFor: () => st, activeIdx: 0, els,
    req: async () => ({ ok, status: ok ? 200 : 503, json: async () => ({}) }),
    renderRead() {}, autosize() {}, updateHints() {}, poll() {}, setTimeout() {},
  });
  return {
    els,
    // As sendMessage does: the composer is emptied while the request is in flight.
    async send(t, succeeds) {
      ok = succeeds;
      const done = sendEchoed(0, "qe", { index: 0, text: t }, t, []);
      els.msg.value = "";
      await done;
    },
    poll(turns) { settleEchoes(st, turns); return left(); },
  };
  function left() { return (st.echoes || []).map((e) => ({ text: e.text, failed: e.failed })); }
}

const first = page();
await first.send(text, true);
const sent = first.poll([text]);

const again = page();
await again.send(text, false);
const refused = again.poll([]);
const restored = again.els.msg.value;
await again.send(restored, true);
const retried = again.poll([text]);
console.log(JSON.stringify({ sent, refused, restored, retried }));
"""


def run() -> Finding | None:
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", _PROBE, str(REPO_ROOT / "tests/js/harness.mjs"),
         str(STATIC_DIR / "app.js"), str(STATIC_DIR / "work.js"), _TEXT],
        capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        # The probe broke, not the console: MALFORMED.
        raise RuntimeError(f"node exited {proc.returncode}: {proc.stderr.strip()[-600:]}")
    got = json.loads(proc.stdout)

    marked = [{"text": _TEXT, "failed": True}]
    if got["sent"] != [] or got["refused"] != marked or got["restored"] != _TEXT:
        return Finding(
            failure_class=FailureClass.COLLAPSED_SENTINEL,
            summary="control: a plain send did not settle, or a refused one was not kept as failed",
            witness=json.dumps(got), site=_SITE)
    if not got["retried"]:
        return None
    return Finding(
        failure_class=FailureClass.INVARIANT_FALSIFIED,
        summary="a message stays marked not sent after its retry reached the session",
        witness=f"after the retry's turn arrived the read view still held {json.dumps(got['retried'])}",
        site=_SITE,
    )


CASE = Case(
    name="console-not-sent-marker-outlives-successful-retry",
    tier=Tier.FAST,
    substrate=(Substrate.NEEDS_NODE,),
    classes=(FailureClass.INVARIANT_FALSIFIED, FailureClass.COLLAPSED_SENTINEL),
    summary="a failed send's \"not sent\" copy is gone once a retry of it lands",
    run=run,
    issue=593,
    fixed=True,
)
