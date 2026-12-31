// static/net.js: a request that fails instead of hanging, and a read asked again on the
// browser's other connection when the first is silent. Run against a `fetch` stood in per
// connection (the request's `credentials`), on a clock small enough to wait out.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { suite, check, done } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static/net.js"), "utf8");

const HEDGE = 20;
/** net.js over `lanes` ({"same-origin", omit}: "dead" or an answer), and the requests it made. */
function net(lanes) {
  const asked = [];
  const fetch = (url, o) => {
    asked.push({ lane: o.credentials, method: o.method || "GET", signal: o.signal });
    const how = lanes[o.credentials];
    return new Promise((resolve, reject) => {
      o.signal.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })));
      if (how instanceof Error) reject(how);
      else if (how !== "dead") resolve(how);
    });
  };
  const shipped = src.replace("const HEDGE_MS = 1200", `const HEDGE_MS = ${HEDGE}`);
  if (!shipped.includes(`= ${HEDGE};`)) throw new Error("net.js no longer declares HEDGE_MS as this test reads it");
  const { netFetch } = new Function("fetch", shipped + "\nreturn { netFetch };")(fetch);
  return { netFetch, asked, lanes };
}
const good = { ok: true, status: 200 }, refused = { ok: false, status: 401 };
const outcome = (p) => p.then((r) => r, (e) => e);

suite("net.js — a request that is answered");
{
  const n = net({ "same-origin": good, omit: good });
  check("its answer is the answer", await n.netFetch("api/panes", null, 500) === good);
  await new Promise((r) => setTimeout(r, HEDGE * 2));
  check("and it is asked once", n.asked.length === 1 && n.asked[0].lane === "same-origin");
  check("the body can still be read: the request is not dropped", !n.asked[0].signal.aborted);
  const no = net({ "same-origin": refused, omit: good });
  check("a refusal is an answer, not silence", await no.netFetch("api/panes", null, 500) === refused && no.asked.length === 1);
}

suite("net.js — a connection that has gone silent");
{
  const n = net({ "same-origin": "dead", omit: good });
  check("a read is answered on the other connection", await n.netFetch("api/panes", null, 500) === good);
  check("the silent attempt is dropped and the good one is not", n.asked[0].signal.aborted && !n.asked[1].signal.aborted);
  await n.netFetch("api/panes", null, 500);
  check("the next request starts where the answer came from", n.asked[2].lane === "omit" && n.asked.length === 3);
  n.lanes.omit = "dead"; n.lanes["same-origin"] = good;
  check("and it moves back when that one dies", await n.netFetch("api/panes", null, 500) === good
    && await outcome(n.netFetch("api/send", { method: "POST" }, 500)) === good
    && n.asked[n.asked.length - 1].lane === "same-origin");
}
{
  const n = net({ "same-origin": "dead", omit: good });
  const e = await outcome(n.netFetch("api/send", { method: "POST" }, HEDGE * 3));
  check("a write is never sent twice", n.asked.length === 1 && e.name === "AbortError");
  const cookies = net({ "same-origin": "dead", omit: refused });
  const late = await outcome(cookies.netFetch("api/panes", null, HEDGE * 3));
  check("a second attempt that is refused is not the answer", late.name === "AbortError");
  const both = net({ "same-origin": "dead", omit: "dead" });
  check("with both silent it fails at the timeout, never hangs",
    (await outcome(both.netFetch("api/panes", null, HEDGE * 3))).name === "AbortError" && both.asked.length === 2);
  const down = new Error("refused");
  check("a connection refused outright fails at once",
    await outcome(net({ "same-origin": down, omit: good }).netFetch("api/panes", null, 500)) === down);
}

done();
