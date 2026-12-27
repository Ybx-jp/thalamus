// A call standing on its own in the read view opens in place to its input and output.

import { extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const node = () => ({
  hidden: true, dataset: {}, kids: [], text: "",
  set textContent(v) { this.text = v; this.kids = []; },
  get textContent() { return this.text; },
  append(...k) { this.kids.push(...k); },
});
const el$ = (tag, cls, text) => ({ tag, cls, text });

// One row, its item's status, and what the server answers.
function rig(status, answer) {
  const body = node();
  const item = { id: 7, status };
  const asked = [];
  const { toggleBody } = evaluate(extractFunction("toggleBody"), ["toggleBody"], {
    el$, readStateFor: () => ({ items: new Map([[7, item]]) }),
    req: async (url) => { asked.push(url); return { ok: answer.ok !== false, status: 404, json: async () => answer }; },
  });
  return { body, item, asked, tap: () => toggleBody(1, 7, { querySelector: () => body }) };
}
const words = (b) => b.kids.map((k) => k.text).join("|");

suite("a call on its own — opened in place");
const a = rig("done", { input: "ls -la", input_label: "command", body: "total 0" });
await a.tap();
check("the command is shown above its output", words(a.body) === "command|ls -la|output|total 0");
await a.tap();
check("a second tap shuts it", a.body.hidden);
await a.tap();
check("a finished call is asked for once", a.asked.length === 1 && !a.body.hidden);

const b = rig("pending", { input: "sleep 60", input_label: "command", body: "" });
await b.tap();
check("a running call shows its command and says it is running",
  words(b.body) === "command|sleep 60|output|(still running)");
b.item.status = "done";
await b.tap(); await b.tap();
check("and is asked for again on the next opening",
  b.asked.length === 2 && words(b.body).endsWith("(no output)"));

const c = rig("done", { ok: false, error: "no such item" });
await c.tap();
check("a refused request says so, and is not kept",
  c.body.text === "(could not load)" && !c.body.dataset.loaded);

done();
