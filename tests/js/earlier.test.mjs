// Loading the read view's earlier items as the reader nears the top of the feed.

import { readApp, extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const src = readApp();
const body = ["loadEarlier", "pageEarlier"].map((n) => extractFunction(n, src)).join("\n");

// A page holding items first..newest of a server that keeps oldest..newest. Each drawn
// item is `px` tall; the reader is at the very top. `reply` can change an answer.
function world({ first, oldest = 1, newest = 200, px = 40, reply = (d) => d }) {
  const st = { sid: "s", epoch: "e", items: new Map(), order: [], runs: new Map() };
  for (let id = first; id <= newest; id++) { st.order.push(id); st.items.set(id, { id }); }
  let drawn = [...st.order];   // what the DOM holds: it changes on a render
  const asked = [];
  const sc = { scrollTop: 0, clientHeight: 800, getBoundingClientRect: () => ({ top: 0 }) };
  const row = (id) => ({ id, isConnected: true, getBoundingClientRect: () => {
    const top = drawn.indexOf(id) * px - sc.scrollTop;
    return { top, bottom: top + px };
  } });
  const readState = new Map([[1, st]]);
  const req = async (url) => {
    const q = new URLSearchParams(url.split("?")[1]);
    const from = Number(q.get("from")), before = Number(q.get("before") || Infinity);
    asked.push([from, before]);
    const items = [];
    for (let id = Math.max(from, oldest); id <= newest && id < before; id++) items.push({ id });
    const d = reply({ available: true, session_id: "s", epoch: "e", items,
                      runs: [{ id: 7, words: "sent" }] });
    return { ok: true, json: async () => d };
  };
  const { loadEarlier, pageEarlier } = evaluate(
    "let pagingEarlier = false;\n" + body, ["loadEarlier", "pageEarlier"],
    { req, readState, readStateFor: (i) => readState.get(i), activeIdx: 1, readShownIdx: 1,
      readMode: true, EARLIER_PAGE: 60, scroller: () => sc, renderRead: () => { drawn = [...st.order]; },
      els: { read: { get children() { return drawn.map(row); } } } });
  return { st, sc, asked, readState, loadEarlier, pageEarlier };
}

suite("earlier items — paging");
{
  const w = world({ first: 141 });
  await w.pageEarlier();
  check("one page, ending where the feed begins",
    JSON.stringify(w.asked) === "[[81,141]]" && w.st.order[0] === 81);
  check("the row in view stays where it was", w.sc.scrollTop === 60 * 40);
  await w.pageEarlier();
  check("away from the top nothing is asked", w.asked.length === 1);
  w.sc.scrollTop = 0; await w.pageEarlier();
  w.sc.scrollTop = 0; await w.pageEarlier();
  check("back to the first item, in order",
    w.st.order.length === 200 && w.st.order.every((id, i) => id === i + 1));
  w.sc.scrollTop = 0; await w.pageEarlier();
  check("nothing is before item 1, so nothing is asked", w.asked.length === 3);
}
{
  const w = world({ first: 141, px: 1 });
  await w.pageEarlier();
  check("pages too short to fill a screen are followed by the next", w.st.order[0] === 1);
}
{
  const w = world({ first: 141, oldest: 141 });
  await w.pageEarlier(); await w.pageEarlier();
  check("a server with nothing older is asked once", w.asked.length === 1);
}
{
  const w = world({ first: 141 });
  await Promise.all([w.pageEarlier(), w.pageEarlier()]);
  check("two scrolls during a load ask once", w.asked.length === 1);
}

suite("earlier items — what is merged");
{
  const w = world({ first: 141, reply: (d) => ({ ...d, items: [{ id: 140 }, { id: 201 }] }) });
  w.st.runs.set(7, { id: 7, words: "held" });
  await w.loadEarlier(1, 81);
  check("an item newer than the feed is left to the poll",
    w.st.items.has(140) && !w.st.items.has(201));
  check("a work line already held is kept", w.st.runs.get(7).words === "held");
}
{
  const w = world({ first: 141, reply: (d) => ({ ...d, epoch: "restarted" }) });
  await w.pageEarlier();
  check("another process's items are dropped, and the end is not declared",
    w.st.order[0] === 141 && !w.st.noEarlier && w.asked.length === 1);
}
done();
