// The board page (static/board.js): the pure parts — how an eval result becomes a
// render model, how the grid places and pushes widgets, and how the app-widget host
// routes and gates messages from sandboxed frames. The host's rule is that a message
// is identified by the window that sent it and by nothing it says about itself, so
// that is asserted directly rather than through a browser.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import {
  extractFunction, extractRegion, evaluate, stripComments,
  suite, check, lacksMatch, done,
} from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATIC = path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static");
const src = fs.readFileSync(path.join(STATIC, "board.js"), "utf8");
const html = fs.readFileSync(path.join(STATIC, "board.html"), "utf8");

const NAMES = ["overlaps", "clampBox", "placeWidget", "firstFreeSlot", "normalizeLayout", "phoneOrder", "phoneFlow",
  "cellAt", "barsModel", "lineModel", "evalModel", "cardTitle", "windowLabel", "compareLabel", "writeGate",
  "routeAppMessage", "pairModel", "pairSide", "digestLines", "pickBody",
  "candModel", "owesNotice", "tallyView", "shippedLine", "barWords", "candStatusLine",
  "isOpen", "dayWords", "changeRows", "closedWords", "noteSource", "citeGroups",
  "sessionItem", "sessionContext", "sessionGranted", "sessionState", "pointCommands", "fenShape", "drawCommands",
  "foundModel", "foundOrder"];
// The dispatch card's pure parts live in dispatch.js, shared with the jobs pages.
const DISPATCH_NAMES = ["userJustActed", "consoleLink", "httpsUrl", "dispatchModel", "dispatchMoving"];
const surface = fs.readFileSync(path.join(STATIC, "surface.js"), "utf8");
const dispatch = fs.readFileSync(path.join(STATIC, "dispatch.js"), "utf8");
const F = evaluate([extractRegion("const PAIR_WIDGET", "\n\n// ----", src),
  extractRegion("const SESSION_ITEMS", "\n\n/**", src), extractRegion("const DRAW_SQUARE", "\n\n/**", src),
  ...NAMES.map((n) => extractFunction(n, src)), ...DISPATCH_NAMES.map((n) => extractFunction(n, dispatch)),
  extractFunction("findingShape", surface)].join("\n"), [...NAMES, ...DISPATCH_NAMES]);

const box = (id, x, y, w, h) => ({ id, x, y, w, h });
const at = (ws, id) => { const o = ws.find((w) => w.id === id); return [o.x, o.y, o.w, o.h].join(","); };
const anyOverlap = (ws) => ws.some((a, i) => ws.some((b, j) => i < j && F.overlaps(a, b)));

suite("board — grid boxes");
check("a box is clamped to 4 columns and 3 rows", JSON.stringify(F.clampBox({ x: 3, y: -2, w: 9, h: 7 }, 4, 3))
  === JSON.stringify({ x: 0, y: 0, w: 4, h: 3 }));
check("a box past the right edge is pulled back inside", at([Object.assign({ id: "a" }, F.clampBox({ x: 3, y: 1, w: 2, h: 1 }, 4, 3))], "a") === "2,1,2,1");
check("w and h below 1 become 1", at([Object.assign({ id: "a" }, F.clampBox({ x: 0, y: 0, w: 0, h: -1 }, 4, 3))], "a") === "0,0,1,1");
check("touching edges do not overlap", !F.overlaps(box("a", 0, 0, 1, 2), box("b", 1, 0, 1, 2))
  && !F.overlaps(box("a", 0, 0, 2, 2), box("b", 0, 2, 2, 1)));
check("a shared cell overlaps", F.overlaps(box("a", 0, 0, 2, 2), box("b", 1, 1, 1, 1)));

suite("board — placing pushes down, never sideways, never up");
{
  const ws = [box("a", 0, 0, 1, 2), box("b", 1, 0, 2, 2), box("c", 3, 0, 1, 2), box("d", 0, 2, 2, 3)];
  const moved = F.placeWidget(ws, "a", 1, 0, 1, 2, 4, 3);
  check("the moved widget takes the cell it was dropped on", at(moved, "a") === "1,0,1,2");
  check("what it landed on goes below it", at(moved, "b") === "1,2,2,2");
  check("the push cascades to what that lands on", at(moved, "d") === "0,4,2,3");
  check("a widget it did not touch stays", at(moved, "c") === "3,0,1,2");
  check("nothing overlaps afterwards", !anyOverlap(moved));
  check("the input layout is untouched", at(ws, "a") === "0,0,1,2" && at(ws, "b") === "1,0,2,2");
  const grown = F.placeWidget(ws, "c", 3, 0, 1, 3, 4, 3);
  check("a resize pushes too", at(grown, "c") === "3,0,1,3" && !anyOverlap(grown));
  const wide = F.placeWidget(ws, "a", 0, 0, 4, 1, 4, 3);
  check("a full-width resize pushes the whole row", !anyOverlap(wide) && at(wide, "b") === "1,1,2,2");
  check("an unknown id changes nothing", JSON.stringify(F.placeWidget(ws, "zz", 0, 0, 1, 1, 4, 3)) === JSON.stringify(ws));
}

suite("board — free slots and stored layouts");
{
  const ws = [box("a", 0, 0, 1, 2), box("b", 1, 0, 2, 2), box("c", 3, 0, 1, 2)];
  check("the first free slot is the first row with room", JSON.stringify(F.firstFreeSlot(ws, 2, 2, 4)) === '{"x":0,"y":2}');
  check("a 1-wide slot finds a hole beside a 1-wide widget",
    JSON.stringify(F.firstFreeSlot([box("a", 0, 0, 1, 1)], 1, 1, 4)) === '{"x":1,"y":0}');
  const fixed = F.normalizeLayout([box("a", 0, 0, 2, 2), box("b", 1, 1, 2, 2), { id: "c", kind: "note", w: 1, h: 1 }], 4, 3);
  check("an overlapping stored layout is settled", !anyOverlap(fixed));
  check("a widget with no box is given one", Number.isFinite(fixed[2].x) && Number.isFinite(fixed[2].y));
  check("a widget's other fields survive normalizing", fixed[2].kind === "note");
  check("the phone reads boxes row by row, left to right",
    F.phoneOrder([box("x", 3, 0, 1, 2), box("y", 0, 2, 2, 3), box("z", 0, 0, 1, 2), box("w", 1, 0, 2, 2)]).join("") === "zwxy");
  // B1: two narrow numbers share a row; a narrow card with no narrow neighbour (the
  // Controls card after a wide inbox) takes the whole row.
  const flow = F.phoneFlow([box("blitz", 0, 0, 1, 2), box("steps", 3, 0, 1, 2), box("series", 1, 0, 2, 2),
    box("inbox", 0, 2, 2, 3), box("controls", 2, 2, 1, 3)]);
  const spans = flow.spans;
  check("two narrow cards of one desktop row share a phone row", spans.blitz === 1 && spans.steps === 1
    && flow.order.join(",") === "blitz,steps,series,inbox,controls", flow.order.join(","));
  check("a narrow card alone on its row stretches to full width", spans.controls === 2, JSON.stringify(spans));
  check("a wide card stays full width", spans.inbox === 2);
}

suite("board — the cell under a pointer");
{
  const rect = { left: 100, top: 50, width: 4 * 100 + 3 * 16 };   // 100 px columns, 16 px gaps
  check("the top-left cell", JSON.stringify(F.cellAt(110, 60, rect, 4, 72, 16)) === '{"x":0,"y":0}');
  check("the second column starts past the first gap", F.cellAt(100 + 116 + 1, 60, rect, 4, 72, 16).x === 1);
  check("the third row", F.cellAt(110, 50 + 2 * 88 + 5, rect, 4, 72, 16).y === 2);
  check("left of the grid clamps to column 0", F.cellAt(0, 60, rect, 4, 72, 16).x === 0);
  check("right of the grid clamps to the last column", F.cellAt(9999, 60, rect, 4, 72, 16).x === 3);
}

suite("board — eval result to render model");
{
  const n = F.evalModel("number", { value: "7 of 16", compare: "previous 6 weeks: 10 of 64", period: "W47", foot: "chess_weekly" });
  check("a number prints the source's value verbatim", n.value === "7 of 16" && n.compare === "previous 6 weeks: 10 of 64");
  check("the edit-mode footer names the table", n.foot === "chess_weekly");
  check("a result with no source line has none", n.source === null);
  const src = F.evalModel("number", { value: "7", foot: "chess_weekly", source: { text: "from chess.com games", job: "chess-sync" } });
  check("the view-mode source keeps its words and its job", src.source.text === "from chess.com games" && src.source.job === "chess-sync");
  check("a source with no job links nowhere", F.evalModel("number", { source: { text: "from job runs", job: null } }).source.job === null);
  check("the title is the widget's, then the period", F.cardTitle("Blitz lost on time", n.period, "Number")
    === "Blitz lost on time · W47");
  check("no period, no suffix", F.cardTitle("Steps today", null, "Number") === "Steps today");
  check("an untitled widget falls back to its kind", F.cardTitle("", null, "Number") === "Number");
  check("a null compare stays null", F.evalModel("number", { value: "742", compare: null }).compare === null);
  const b = F.evalModel("series", { bars: [{ label: "W41", value: 0, text: "0" }, { label: "W42", value: 3 }, { label: "W47", value: 7, text: "7" }] });
  check("counts draw as bars", b.chart === "bars" && b.bars.length === 3);
  check("bars scale to the tallest", b.bars[2].frac === 1 && Math.abs(b.bars[1].frac - 3 / 7) < 1e-9 && b.bars[0].frac === 0);
  check("every bar carries its value as text", b.bars[1].text === "3" && b.bars[0].text === "0");
  check("only the last bar is the current one", b.bars.map((x) => x.current).join() === "false,false,true");
  const l = F.evalModel("series", { line: [{ label: "Jun 2025", value: 11.8, text: "11.8%" }, { label: "Jul", value: 14 },
    { label: "Nov 2026", value: 26.7, text: "26.7%" }] });
  check("shares draw as a line", l.chart === "line" && l.line.points.length === 3);
  check("the line's ends are labelled with the source's text", l.line.first.text === "11.8%" && l.line.last.text === "26.7%"
    && l.line.first.label === "Jun 2025" && l.line.last.label === "Nov 2026");
  check("gridlines run from zero to above the top value", l.line.grid[0] === 1 && Math.abs(l.line.grid[3]) < 1e-9);
  check("the top value sits below the top gridline", l.line.points[2].fy > 0 && Math.abs(l.line.points[2].fy - (1 - 1 / 1.1)) < 1e-9);
  const t = F.evalModel("tail", { rows: [{ time: "10:55", source: "usage", kind: "app_resumed", app: "com.example" }] });
  check("the tail keeps time, source and kind and drops everything else",
    JSON.stringify(t.rows[0]) === '{"time":"10:55","source":"usage","kind":"app_resumed"}');
  const RS = { finding: { verdicts: [{ id: "useful", words: "Useful", ask: "?", reasons: [] }],
    writing: { words: "About the writing", reasons: [] }, note: { placeholder: "", max: 1000 }, saved: "saved" } };
  const i = F.evalModel("inbox", { more: "3 more to rate", ratings: RS, items: [
    { id: "f1", kind: "finding", meta: "Career discovery · blind spot · still open", headline: "h", why: "w", code: null,
      source: { text: "evidence", url: null, run: "r1" }, rating: { label: "useful", reasons: ["new_to_me"], note: null } },
    { id: "f2", kind: "finding", meta: "Resume library check · entry out of date", headline: "only an observation", why: null,
      code: null, source: { text: "pull #359", url: "https://example.com/o/r/pull/359", run: null }, rating: null },
    null, { id: "f3", meta: "no headline" }] });
  check("inbox items reach findingCard as the source sent them", i.items[0].rating.reasons[0] === "new_to_me"
    && i.items[1].rating === null && i.items[1].why === null && i.items[1].source.url.endsWith("/pull/359"));
  check("the inbox carries the rating sets beside its items", i.ratings === RS);
  check("an item that is not an object, or has no words at all, is dropped", i.items.length === 2);
  const old = F.evalModel("inbox", { items: [
    { id: "o1", meta: "m", title: "A title", observation: "What it saw", label: null },
    { id: "o2", meta: "m", title: null, observation: "Only an observation", label: null }] });
  check("an item on the older shape is drawn, not dropped: title as headline, observation as why",
    old.items.length === 2 && old.items[0].headline === "A title" && old.items[0].why === "What it saw"
    && old.items[1].headline === "Only an observation" && old.items[1].why === null);
  check("a widget the scope leaves out is hidden, with nothing else", F.evalModel("inbox", { hidden: true }).hidden === true
    && F.evalModel("app", { hidden: true }).app === undefined && F.evalModel("number", { value: "3" }).hidden === undefined);
  check("the inbox keeps how many are left to rate", i.more === "3 more to rate");
  const c = F.evalModel("control", { items: [{ type: "mute", scope: "career", label: "career notifications", line: "muted until Dec 7", on: false },
    { type: "run", job: "chess-weekly-review", label: "Run chess review now" },
    { type: "auto_apply", job: "career-discover:plan", label: "auto-apply career-discover:plan", on: true }, { type: "shell", cmd: "rm" }] });
  check("controls keep switches, run buttons and auto-apply only", c.items.length === 3 && c.items[0].on === false
    && c.items[1].job === "chess-weekly-review" && c.items[2].on === true);
  check("a note is its text alone", F.evalModel("note", { text: "q", line: "ignored" }).text === "q"
    && !("line" in F.evalModel("note", { text: "q", line: "ignored" })));
  check("a table keeps columns and rows", F.evalModel("table", { columns: ["job"], rows: [["a", 1]] }).rows[0].join() === "a,1");
  const app = F.evalModel("app", { app: "chess-positions",
    tile: { foot: "app · chess positions", source: { text: "from Sunday's chess review", job: "chess-coach" } } });
  check("an app tile's footers come from its tile", app.foot === "app · chess positions"
    && app.source.text === "from Sunday's chess review" && app.source.job === "chess-coach");
  check("an app tile without a suffix titles as the widget alone", app.suffix === null
    && F.cardTitle("Chess positions", app.period || app.suffix) === "Chess positions");
  const held = F.evalModel("app", { app: "qe-held-back", tile: { suffix: 2 } });
  check("an app tile's suffix follows the widget's title", held.suffix === "2"
    && F.cardTitle("Security findings held back", held.period || held.suffix) === "Security findings held back · 2");
  check("an unknown kind renders as unknown, not as a crash", F.evalModel("gauge", {}).unknown === true);
  check("a missing result is survivable", F.evalModel("series", null).bars.length === 0);
}

suite("board — app writes: 4 KB and one a second");
{
  check("a small row passes", F.writeGate(null, 1000, { n: 2, move: "Qd4" }, 4096, 1000).ok);
  const big = F.writeGate(null, 1000, { pad: "x".repeat(5000) }, 4096, 1000);
  check("a row over the cap is refused with its size", !big.ok && /5010 bytes/.test(big.error));
  // 2050 two-byte characters: 2058 characters of JSON, 4108 bytes.
  const multibyte = F.writeGate(null, 1000, { s: "é".repeat(2050) }, 4096, 1000);
  check("the cap counts bytes, not characters", !multibyte.ok && /4108 bytes/.test(multibyte.error));
  check("a second write inside a second is refused", !F.writeGate(1000, 1999, { n: 1 }, 4096, 1000).ok);
  check("a write a second later passes", F.writeGate(1000, 2000, { n: 1 }, 4096, 1000).ok);
  check("a non-object row is refused", !F.writeGate(null, 0, "row", 4096, 1000).ok && !F.writeGate(null, 0, [1], 4096, 1000).ok
    && !F.writeGate(null, 0, null, 4096, 1000).ok);
}

suite("board — app messages are routed by source only");
{
  const tileWin = { name: "tile" }, fullWin = { name: "full" }, stranger = { name: "other" };
  const reg = new Map([[tileWin, { widgetId: "w1", app: "chess-positions", mode: "tile" }],
                       [fullWin, { widgetId: "w1", app: "chess-positions", mode: "full" }]]);
  check("a window the host did not register is dropped", F.routeAppMessage(reg, stranger, { thalamus: "app/ready" }) === null);
  const spoof = F.routeAppMessage(reg, tileWin, { thalamus: "app/write", id: "x", row: {}, app: "other-app", widget: "w9" });
  check("an app or widget named in the body is ignored", spoof.entry.app === "chess-positions" && spoof.entry.widgetId === "w1");
  check("ready asks for data", F.routeAppMessage(reg, tileWin, { thalamus: "app/ready" }).act === "data");
  check("a tile may open", F.routeAppMessage(reg, tileWin, { thalamus: "app/open" }).act === "open");
  check("a tile may not close", F.routeAppMessage(reg, tileWin, { thalamus: "app/close" }) === null);
  check("the full-screen frame may close", F.routeAppMessage(reg, fullWin, { thalamus: "app/close" }).act === "close");
  check("the full-screen frame may not open another", F.routeAppMessage(reg, fullWin, { thalamus: "app/open" }) === null);
  check("a resize is clamped", F.routeAppMessage(reg, tileWin, { thalamus: "app/resize", height: 99999 }).height === 640
    && F.routeAppMessage(reg, tileWin, { thalamus: "app/resize", height: 0 }).height === 40
    && F.routeAppMessage(reg, tileWin, { thalamus: "app/resize", height: 72 }).height === 72);
  check("a write echoes the app's own id", F.routeAppMessage(reg, tileWin, { thalamus: "app/write", id: "c1", row: { n: 1 } }).id === "c1");
  check("an oversized id is not echoed", F.routeAppMessage(reg, tileWin, { thalamus: "app/write", id: "x".repeat(65), row: {} }).id === null);
  const opened = F.routeAppMessage(reg, tileWin, { thalamus: "app/open", view: "b6eaff59c7a5", sheet: true });
  check("a tile may open on one view, as a sheet", opened.act === "open" && opened.view === "b6eaff59c7a5" && opened.sheet === true);
  const plain = F.routeAppMessage(reg, tileWin, { thalamus: "app/open" });
  check("an open naming nothing is a full screen on the page's own first view", plain.view === null && plain.sheet === false);
  check("a view that could carry a path or a query is dropped, not the open",
    F.routeAppMessage(reg, tileWin, { thalamus: "app/open", view: "../x?y" }).view === null
    && F.routeAppMessage(reg, tileWin, { thalamus: "app/open", view: "x".repeat(65) }).view === null);
  check("only a literal true asks for a sheet", F.routeAppMessage(reg, tileWin, { thalamus: "app/open", sheet: "yes" }).sheet === false);
  const run = F.routeAppMessage(reg, tileWin, { thalamus: "app/run", run: "673b58ea0f6f4e43935b6b5f25c4ca9b" });
  check("either frame may ask for a run's page", run.act === "run" && run.run === "673b58ea0f6f4e43935b6b5f25c4ca9b"
    && F.routeAppMessage(reg, fullWin, { thalamus: "app/run", run: "673b58ea" }).act === "run");
  check("a run that is not a run id is dropped", F.routeAppMessage(reg, tileWin, { thalamus: "app/run", run: "../job/x" }) === null
    && F.routeAppMessage(reg, tileWin, { thalamus: "app/run", run: "ABC123" }) === null
    && F.routeAppMessage(reg, tileWin, { thalamus: "app/run" }) === null);
  const link = F.routeAppMessage(reg, fullWin, { thalamus: "app/link", url: "https://github.com/Ybx-jp/claims-ledger/issues/92" });
  check("an https link is opened", link.act === "link" && link.url === "https://github.com/Ybx-jp/claims-ledger/issues/92");
  check("a link that is not https is dropped", ["http://example.com/", "javascript:alert(1)", "data:text/html,x",
    "jobs.html#/run/1", "", null, 7].every((u) => F.routeAppMessage(reg, fullWin, { thalamus: "app/link", url: u }) === null));
  check("a non-protocol message is dropped", F.routeAppMessage(reg, tileWin, "hello") === null
    && F.routeAppMessage(reg, tileWin, { thalamus: "app/eval" }) === null);
}

suite("board — editor words for the source's enums");
check("current week reads as this week", F.windowLabel("current", "week") === "this week");
check("current day reads as today", F.windowLabel("current", "day") === "today");
check("all reads as all time", F.windowLabel("all", "month") === "all time");
check("an unknown window prints its id", F.windowLabel("rolling", "week") === "rolling");
check("compare 6 weeks", F.compareLabel(6, "week") === "previous 6 weeks, summed");
check("compare 1 month is singular", F.compareLabel(1, "month") === "previous 1 month, summed");
check("no compare", F.compareLabel(null, "week") === "nothing");

suite("board — the pair widget (N9)");
{
  const fnd = (id, headline, why = null) => ({ id, headline, why });
  const raw = {
    pair: { id: "p_0123456789abcdef", job: "qe-dive", job_label: "qe dive", input: "master at 4d6103b",
      runs: [
        { key: "raaaaaa", findings: [fnd("f1", "A1", "why a1"), fnd("f2", "A2"), fnd("f3", "A3"), fnd("f4", "A4"),
                                    fnd("f5", "A5"), fnd("f6", "A6")], digest: null },
        { key: "rbbbbbb", findings: [fnd("f1", "B1"), fnd("f2", "B2"), fnd("f3", "B3")], digest: null }],
      same: [["raaaaaa:f5", "rbbbbbb:f2"], ["rbbbbbb:f3", "raaaaaa:f6"]], pick: null },
    waiting: 1, widget: "pair-v1",
  };
  const m = F.evalModel("pair", raw);
  check("the job's words go after the card title, the way a period does", m.suffix === "qe dive"
    && F.cardTitle("Which run did better?", m.suffix, "Pair") === "Which run did better? · qe dive");
  check("the widget version is the edit-mode footer", m.foot === "pair-v1");
  check("waiting is a count", m.waiting === 1);
  const a = F.pairSide(m.pair, 0), b = F.pairSide(m.pair, 1);
  check("a block is labelled by its place and its count", a.label === "First run · 6 findings"
    && b.label === "Second run · 3 findings" && a.tab === "First run · 6");
  check("only-here headlines, three at most, in the run's order", JSON.stringify(a.headlines) === '["A1","A2","A3"]');
  check("the rest of the only-here findings are counted", a.more === "+ 1 more");
  check("shared findings fold into one line naming the other run", a.shared === "+ 2 the second run also found"
    && b.shared === "+ 2 the first run also found");
  check("a match is read whichever side it names first", JSON.stringify(b.headlines) === '["B1"]');
  check("the sheet says which findings the other run found too",
    a.findings[4].meta === "the second run found this too" && a.findings[0].meta === "only in this run");
  check("the sheet shows every finding, why included", a.findings.length === 6 && a.findings[0].why === "why a1");

  const noSame = F.evalModel("pair", Object.assign({}, raw, { pair: Object.assign({}, raw.pair, { same: undefined }) }));
  const n0 = F.pairSide(noSame.pair, 0);
  check("with no same list the block lists its headlines and draws no shared line",
    JSON.stringify(n0.headlines) === '["A1","A2","A3"]' && n0.more === "+ 3 more" && n0.shared === null);
  check("with no same list the sheet claims nothing about the other run", n0.findings.every((f) => f.meta === null));
  const bogus = F.evalModel("pair", Object.assign({}, raw, { pair: Object.assign({}, raw.pair,
    { same: [["raaaaaa:f1", "raaaaaa:f2"], ["rzzzzzz:f1", "rbbbbbb:f1"]] }) }));
  check("a match that does not name one finding on each side folds nothing", F.pairSide(bogus.pair, 0).shared === null
    && F.pairSide(bogus.pair, 1).shared === null);

  const dg = F.evalModel("pair", Object.assign({}, raw, { pair: Object.assign({}, raw.pair, { input: null, same: [], runs: [
    { key: "raaaaaa", findings: [], digest: { title: "memory arms", markdown: "## Answer\n\n- **First point**\n  more\n- third\n- fourth" } },
    raw.pair.runs[1]] }) }));
  const d0 = F.pairSide(dg.pair, 0);
  check("a null input draws no input line", dg.pair.input === null);
  check("a digest run shows its title and its first three lines as text",
    d0.digest.title === "memory arms" && JSON.stringify(d0.digest.lines) === '["Answer","First point","more"]');
  check("a digest run's label and tab carry no finding count", d0.label === "First run" && d0.tab === "First run");
  check("the sheet gets the digest's Markdown whole", d0.markdown.startsWith("## Answer") && d0.findings.length === 0);
  check("digest lines skip rules and fences and unwrap links",
    JSON.stringify(F.digestLines("---\n```\ncode line\n```\n[a link](https://x.y) here", 3)) === '["code line","a link here"]');

  const empty = F.evalModel("pair", { pair: null, waiting: 0, widget: "pair-v1" });
  check("no pair: no job after the title, nothing to judge", empty.pair === null && empty.suffix === null
    && F.cardTitle("Which run did better?", empty.suffix, "Pair") === "Which run did better?");
  check("a pair without two runs is an error, not a one-sided card",
    !!F.evalModel("pair", { pair: Object.assign({}, raw.pair, { runs: [raw.pair.runs[0]] }), waiting: 0 }).error);
  const picked = F.evalModel("pair", Object.assign({}, raw, { pair: Object.assign({}, raw.pair, { pick: { pick: "same", note: "x" } }) }));
  check("a served pick comes back for J3", picked.pair.pick.pick === "same" && picked.pair.pick.note === "x");

  const body = F.pickBody(m.pair, "rbbbbbb", { note: null, ms: 41200.4, opened: { raaaaaa: 9300.7 }, from: "card",
    changedFrom: null, width: 412.2 });
  check("a pick sends the keys in drawing order", JSON.stringify(body.shown) === '["raaaaaa","rbbbbbb"]');
  check("a pick sends whole milliseconds, a zero for a run never opened", body.ms_to_pick === 41200
    && body.opened.raaaaaa === 9301 && body.opened.rbbbbbb === 0);
  check("a pick names its widget version and the viewport", body.widget === "pair-v1" && body.width === 412
    && body.from === "card" && body.changed_from === null && body.note === null);
  const note = F.pickBody(m.pair, "same", { note: "  kept  ", ms: undefined, opened: null, from: undefined, changedFrom: null });
  check("a note with no measurements sends nulls, not zeros", note.ms_to_pick === null && note.opened === null
    && note.from === null && note.width === null && note.note === "  kept  ");
  const keys = Object.keys(body).sort().join(",");
  check("a pick body carries exactly the fields N9 §9 names",
    keys === "changed_from,from,ms_to_pick,note,opened,pick,shown,widget,width");
  check("no word on the card or sheet names an arm", !/arm|memory|baseline|candidate|control/i.test(
    JSON.stringify([a, b].map((s) => [s.label, s.tab, s.more, s.shared, s.findings.map((f) => f.meta)]))));
}

suite("board — changes retros proposed (N9 J4, J5)");
{
  const base = { id: "c_3fa09c2d41e8", job_label: "qe dive", headline: "Check against master", what: "w", why: "y",
    cites: [{ text: "Retro note", url: "https://example.com/n" }, { text: "Local", url: "jobs.html#/run/1" }, { url: "x" }],
    edit: { out: "old", in: "new" }, tally: { judged: 9, change: 5, current: 2, same: 2, as_of: "2026-11-30" },
    bar: { fraction: 1.7, words: "About halfway" }, auto_apply: true, steady: null, status: "testing",
    shipped_by: null, acted: true };
  const c = F.candModel(base);
  check("a cite links only to https, keeps its words otherwise, and needs words",
    c.cites.length === 2 && c.cites[0].url === "https://example.com/n" && c.cites[1].url === null);
  check("an edit on the older shape is one part", JSON.stringify(c.edit) === '{"parts":[{"out":"old","in":"new"}]}');
  const pe = F.candModel(Object.assign({}, base, { edit: { parts: [{ out: "", in: "a" }, { out: "b", in: "" }, { out: "", in: "" }] } }));
  check("parts keep prompt order and drop empty ones", JSON.stringify(pe.edit.parts) === '[{"out":"","in":"a"},{"out":"b","in":""}]');
  check("a note says how often he wrote it", [1, 2, 3, 7].map(F.noteSource).join("|")
    === "Your note|You wrote this twice|You wrote this three times|You wrote this 7 times");
  const cm = F.candModel(Object.assign({}, base, { cites: [
    { kind: "note", text: "What is the subject?", url: null, times: 2, finding: "f1" },
    { kind: "number", text: "Findings you rated precise: 0 of 3", job_label: "roles review" },
    { kind: "number", text: "Findings you rated clearly explained: 0 of 3", job_label: "roles review" },
    { kind: "number", text: "Replies: 2", job_label: "applications" }] }));
  const g = F.citeGroups(cm.cites);
  check("a note's words are drawn in curly quotes with where they came from",
    g[0].quote === "“What is the subject?”" && g[0].source === "You wrote this twice" && g[0].finding === "f1");
  check("consecutive numbers from one job share one source line", g.length === 3 && g[1].lines.length === 2
    && g[1].jobLabel === "roles review" && g[2].jobLabel === "applications");
  check("the bar's fraction is held to 0–1", c.bar.fraction === 1);
  check("a status the page does not know reads as dropped", F.candModel(Object.assign({}, base, { status: "undecided" })).status === "dropped");
  check("a knob edit keeps its name and both values",
    JSON.stringify(F.candModel(Object.assign({}, base, { edit: { knob: "max_findings", from: 5, to: 3 } })).edit)
      === '{"knob":"max_findings","from":"5","to":"3"}');
  check("J5 is owed only for a ship by itself not yet kept or undone",
    F.owesNotice(F.candModel(Object.assign({}, base, { status: "shipped", shipped_by: "itself", acted: false })))
    && !F.owesNotice(F.candModel(Object.assign({}, base, { status: "shipped", shipped_by: "itself", acted: true })))
    && !F.owesNotice(F.candModel(Object.assign({}, base, { status: "shipped", shipped_by: "you", acted: false })))
    && !F.owesNotice(c));
  check("a candidate without acted owes nothing", F.candModel(Object.assign({}, base, { acted: undefined })).acted === true);
  const tv = F.tallyView(c.tally);
  check("the tally is one sentence with the count", tv.sentence === "You judged 9 pairs. The change did better in 5.");
  check("the three rows are labelled and scaled to the largest", tv.rows.map((r) => r.label + ":" + r.count + ":" + r.frac.toFixed(2)).join("|")
    === "The change better:5:1.00|The current setup better:2:0.40|About the same:2:0.40");
  check("no pairs judged yet is said, not drawn as zeros", F.tallyView({ judged: 0, change: 0, current: 0, same: 0 }).sentence
    === "You have not judged a pair from this test yet." && F.tallyView({ judged: 0, change: 0, current: 0, same: 0 }).rows.every((r) => r.frac === 0));
  check("one pair is singular", F.tallyView({ judged: 1, change: 1, current: 0, same: 0 }).sentence.startsWith("You judged 1 pair."));
  check("J5's body is the counts it shipped on", F.shippedLine(c.tally)
    === "It cleared the bar after 9 of your judgements: the change did better in 5, the current setup in 2, about the same in 2.");
  const on = F.barWords(c, "2026-11-30");
  check("with auto-apply on, the bar ends where it ships by itself", on.end === "ships by itself here"
    && on.auto === "Auto-apply is on for qe dive. These counts are as of this morning; today's picks join them tomorrow.");
  const off = F.barWords(Object.assign({}, c, { autoApply: false }), "2026-12-01");
  check("with auto-apply not on and no reason sent, the line claims no reason", off.end === "ships by itself here"
    && off.auto.startsWith("Auto-apply is not on for qe dive right now, so it ships only if you ship it."));
  check("counts from an earlier day name that day", off.auto.includes("as of 2026-11-30"));
  const held = F.candModel(Object.assign({}, base, { auto_apply: false, auto_apply_note: "Auto-apply is off.",
    held: "It won't ship by itself until you've picked a side 10 times; you have 9." }));
  check("held replaces the auto-apply line, and the as-of sentence follows (J4c)", F.barWords(held, "2026-11-30").auto
    === "It won't ship by itself until you've picked a side 10 times; you have 9. These counts are as of this morning; today's picks join them tomorrow.");
  const shut = F.candModel(Object.assign({}, base, { status: "shipped", shipped_by: "itself",
    closed: { on: "2026-11-28", words: "Shipped by itself" } }));
  check("a closed change gets no line under its bar", F.barWords(shut, "2026-11-30").auto === null);
  const paused = F.candModel(Object.assign({}, base, { auto_apply: false,
    auto_apply_note: "Shipping by itself is paused for every change." }));
  check("the source's reason replaces the page's line", F.barWords(paused, "2026-11-30").auto
    === "Shipping by itself is paused for every change. These counts are as of this morning; today's picks join them tomorrow.");
  check("the meta line is the source's, else the job's name",
    F.candModel(Object.assign({}, base, { meta: "qe dive · a prompt edit" })).meta === "qe dive · a prompt edit"
    && c.meta === "qe dive");
  check("a closed change says its source's words and the day (N10 §7)", F.candStatusLine(shut) === "Shipped by itself, Nov 28."
    && F.candStatusLine(c) === null);
  check("a source that sends no closed is read by its status", [["shipped", "itself"], ["shipped", "you"], ["dropped", null], ["undone", null]]
    .map(([s, by]) => F.candStatusLine(Object.assign({}, c, { status: s, shippedBy: by }))).join("|")
    === "Shipped by itself.|Shipped.|Dropped.|Undone.");
  check("route is read when sent, else by the tally", c.route === "test"
    && F.candModel(Object.assign({}, base, { tally: null })).route === "approval"
    && F.candModel(Object.assign({}, base, { route: "approval" })).route === "approval");
  check("a day prints as the month and day", F.dayWords("2026-11-28") === "Nov 28" && F.dayWords("2026-01-05") === "Jan 5"
    && F.dayWords("soon") === "soon");

  const mk = (id, extra) => F.candModel(Object.assign({}, base, { id }, extra));
  const rows = F.changeRows([
    mk("c_a", { headline: "open test" }),
    mk("c_b", { status: "dropped", closed: { on: "2026-11-20", words: "Dropped" } }),
    mk("c_c", { route: "approval", tally: null, bar: null, job_label: "applications" }),
    mk("c_d", { status: "shipped", shipped_by: "itself", closed: { on: "2026-11-28", words: "Shipped by itself" } }),
    mk("c_e", { status: "dropped", closed: { on: "2026-11-12", words: "No clear winner" } }),
  ]);
  check("open rows keep the source's order, tested or not", rows.open.map((r) => r.c.id).join() === "c_a,c_c");
  check("an open row's line is the job and the bar's words", rows.open[0].line === "qe dive · About halfway");
  check("an approval's line says it needs a yes or no", rows.open[1].line === "applications · Needs your yes or no, not tested");
  check("closed rows run newest closed first", rows.closed.map((r) => r.c.id).join() === "c_d,c_b,c_e");
  check("a closed row's line is the job, its words and the day", rows.closed[0].line === "qe dive · Shipped by itself, Nov 28");
  check("nothing open is a list with no open rows", F.changeRows([mk("c_b", { status: "dropped",
    closed: { on: "2026-11-20", words: "Dropped" } })]).open.length === 0);
  const ev = F.evalModel("changes", { candidates: [base, null, { headline: "no id" }], widget: "changes-v1" });
  check("a changes result keeps its candidates and prints its version in edit mode", ev.candidates.length === 1 && ev.foot === "changes-v1");
  check("a changes widget the scope leaves out is hidden", F.evalModel("changes", { hidden: true }).hidden === true);
}

suite("board — a board item's session (the board-and-Claude contract, 4.2)");
{
  const tileWin = { name: "tile" }, fullWin = { name: "full" };
  const reg = new Map([[tileWin, { widgetId: "w1", app: "career-journal", mode: "tile" }],
                       [fullWin, { widgetId: "w1", app: "career-journal", mode: "full" }]]);
  const E = "2026-12-01-0123456789abcdef";
  const item = { kind: "journal-entry", id: E };
  const ask = (extra) => F.routeAppMessage(reg, fullWin, Object.assign({ thalamus: "session/ask", item, text: "Was July a dip?" }, extra));
  check("the full page may watch an item", F.routeAppMessage(reg, fullWin, { thalamus: "session/watch", item }).act === "session-watch");
  check("a tile may not talk about a session", F.routeAppMessage(reg, tileWin, { thalamus: "session/watch", item }) === null
    && F.routeAppMessage(reg, tileWin, { thalamus: "session/ask", item, text: "x" }) === null);
  check("unwatch and console route", F.routeAppMessage(reg, fullWin, { thalamus: "session/unwatch", item }).act === "session-unwatch"
    && F.routeAppMessage(reg, fullWin, { thalamus: "session/console", item }).act === "session-console");
  check("an unknown session message is dropped", F.routeAppMessage(reg, fullWin, { thalamus: "session/start", item }) === null);
  check("a question carries its text, trimmed", ask({ text: "  Was July a dip?  " }).text === "Was July a dip?");
  check("an empty question or one over 2000 characters is dropped", ask({ text: "   " }) === null && ask({ text: "x".repeat(2001) }) === null
    && ask({ text: 7 }) === null);
  check("a context of declared-id shapes passes", JSON.stringify(ask({ context: { view: "by-month", mark: "2026-07" } }).context)
    === '{"view":"by-month","mark":"2026-07"}');
  check("a selector, a value or code in the context is dropped", ask({ context: { mark: "#chart > circle", view: "x();" } }).context === null
    && ask({ context: "by-month" }).context === null);
  check("an item id that could carry a path is dropped", ask({ item: { kind: "journal-entry", id: "../2026-12-01-0123456789abcdef" } }) === null
    && ask({ item: { kind: "journal-entry", id: "2026-12-01-agent-share" } }) === null);
  check("an item kind the board does not know is dropped", ask({ item: { kind: "shell", id: E } }) === null
    && ask({ item: { kind: "toString", id: E } }) === null && ask({ item: null }) === null);
  check("a qe finding's id is 12 hex", F.sessionItem({ kind: "qe-finding", id: "0a1b2c3d4e5f" }) !== null
    && F.sessionItem({ kind: "qe-finding", id: "0a1b2c3d4e5f0" }) === null);
  const apps = [{ id: "career-journal", grant: { sessions: ["journal-entry"] } }, { id: "chess-positions", grant: { read: ["x"] } }];
  check("an app holds a session grant only for the kinds it names", F.sessionGranted(apps, "career-journal", "journal-entry")
    && !F.sessionGranted(apps, "career-journal", "qe-finding") && !F.sessionGranted(apps, "chess-positions", "journal-entry")
    && !F.sessionGranted(apps, "nobody", "journal-entry") && !F.sessionGranted(null, "career-journal", "journal-entry"));
  check("a question goes only while a tap's activation is live", F.userJustActed({ userActivation: { isActive: true } })
    && !F.userJustActed({ userActivation: { isActive: false } }) && !F.userJustActed({}) && !F.userJustActed(null));
  check("the sheet's state follows find before there is a feed", F.sessionState(null, null, null, 0, 60000) === "none"
    && F.sessionState({ binding: "bs-1", live: true }, null, null, 0, 60000) === "live"
    && F.sessionState({ binding: "bs-1", live: true, waiting: true }, null, null, 0, 60000) === "waiting"
    && F.sessionState({ binding: "bs-1", live: false }, null, 1000, 2000, 60000) === "starting"
    && F.sessionState({ binding: "bs-1", live: false }, null, 1000, 70000, 60000) === "ended"
    && F.sessionState({ binding: "bs-1", live: false }, null, null, 2000, 60000) === "ended");
  check("the feed's own state wins once there is one", F.sessionState({ binding: "bs-1", live: true }, "waiting", null, 0, 60000) === "waiting"
    && F.sessionState({ binding: "bs-1", live: false }, "ended", 1000, 2000, 60000) === "ended"
    && F.sessionState({ binding: "bs-1", live: true }, "busy", null, 0, 60000) === "live"
    && F.sessionState({ binding: null }, "live", null, 0, 60000) === "none");
  const seen = new Set();
  const cmds = F.pointCommands([{ id: "1", role: "point", mark: "2026-07" }, { id: "2", role: "assistant", md: "x" },
    { id: "3", role: "point", view: "by-month", mark: null }, { id: "4", role: "point", mark: "document.cookie" },
    { id: "5", role: "point", mark: "-" }, { id: "1", role: "point", mark: "2026-07" }], seen);
  check("a point is relayed once, as declared-id shapes only; \"-\" clears",
    JSON.stringify(cmds) === '[{"mark":"2026-07"},{"view":"by-month","mark":null},{"mark":null}]', JSON.stringify(cmds));
  check("a point already relayed is not relayed again", F.pointCommands([{ id: "1", role: "point", mark: "2026-07" }], seen).length === 0);
  check("the console link names the session and nothing else", F.consoleLink("ab-12") === "./?session=ab-12"
    && F.consoleLink("a&b") === "./?session=a%26b");
}

suite("board — a chess game's session and the coach's board commands");
{
  const G = "0f8c1a2e-5b7d-4c3e-9a1f-2d6b8e4a7c90";
  check("a game's id is a uuid, then an optional _ply", F.sessionItem({ kind: "chess-game", id: G }) !== null
    && F.sessionItem({ kind: "chess-game", id: G + "_23" }) !== null && F.sessionItem({ kind: "chess-game", id: G + "_0" }) !== null);
  check("an id that could carry a path, a bad ply or an upper-case uuid is dropped",
    ["../" + G, G + "_", G + "_023", G + "_1000", G + "_-1", G + "/x", G.toUpperCase(), G + "_2_3", "12345678"]
      .every((id) => F.sessionItem({ kind: "chess-game", id }) === null));
  const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
  check("a FEN is accepted by shape", F.fenShape(START) && F.fenShape("4k3/8/8/8/8/8/8/4K3 b - e3 0 40"));
  check("a malformed FEN is refused", !F.fenShape("") && !F.fenShape(START.replace("w", "x")) && !F.fenShape("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP w KQkq - 0 1")
    && !F.fenShape(START.replace("RNBQKBNR", "RNBQKBN")) && !F.fenShape(START.replace("RNBQKBNR", "RNBKKBNR")) && !F.fenShape(START.replace("KQkq", "QK"))
    && !F.fenShape(START + " x") && !F.fenShape(START.replace("pppppppp", "p3p3p")) && !F.fenShape(null) && !F.fenShape("x".repeat(101)));
  const seen = new Set();
  const cmds = F.drawCommands([
    { id: "c1", role: "draw", by: "coach", clear: "all", position: { ply: 23 }, play: ["e2e4", "e7e5"],
      arrows: [{ from: "e2", to: "e4", role: "idea" }], squares: [{ square: "d5", role: "bad" }] },
    { id: "c2", role: "point", mark: "x" }, { id: "c3", role: "draw", by: "coach", position: { fen: START } },
    { id: "c4", role: "draw", by: "coach", play: ["e2e2"], arrows: [{ from: "z9", to: "e4", role: "good" }], clear: "everything" },
    { id: "c5", role: "draw", by: "coach", position: { ply: 1000 }, arrows: [{ from: "a1", to: "a2", role: "<b>" }] },
    { id: "c1", role: "draw", by: "coach", clear: "arrows" }], seen);
  check("a draw is relayed once, as coach commands, with the fields it holds",
    JSON.stringify(cmds) === JSON.stringify([
      { by: "coach", clear: "all", position: { ply: 23 }, play: ["e2e4", "e7e5"], arrows: [{ from: "e2", to: "e4", role: "idea" }],
        squares: [{ square: "d5", role: "bad" }] },
      { by: "coach", position: { fen: START } }]), JSON.stringify(cmds));
  check("a draw with nothing valid left is dropped and not relayed again", F.drawCommands([{ id: "c4", role: "draw" }], seen).length === 0);
  check("a coach move is never unattributed", cmds.every((c) => c.by === "coach"));
  const many = F.drawCommands([{ id: "m", role: "draw", arrows: Array.from({ length: 30 }, () => ({ from: "a1", to: "h8", role: "good" })) }], new Set());
  check("marks past 16 are cut", many[0].arrows.length === 16);
}

suite("board — what qe found (S3)");
{
  const item = { kind: "qe-finding", id: "0a1b2c3d4e5f" };
  const f = F.foundModel({ item, kind_label: "bug", repo: "thalamus", title: "The references check …", plain: "A citation …",
    repro: "qe reproduced it, and its test is red on master", sendable: true, pr: { url: "https://github.com/o/r/pull/1", state: "MERGED" },
    owner: { scope: "architect", reason: "architect owns thalamus-arch" } });
  check("a found card keeps the source's words", f.title === "The references check …" && f.owner.scope === "architect" && f.sendable
    && f.regression.text === "qe reproduced it, and its test is red on master");
  check("its top line is who found it, where, and what kind", f.line === "qe · thalamus · bug");
  check("a merged test is not linked", f.regression.url === null);
  check("a test still in a pull request is linked, https only",
    F.foundModel({ item, pr: { url: "https://github.com/o/r/pull/2", state: "OPEN" } }).regression.url === "https://github.com/o/r/pull/2"
    && F.foundModel({ item, pr: { url: "javascript:alert(1)", state: "OPEN" } }).regression.url === null);
  check("a card's detail is the source's rest, kept apart from its sentence",
    F.foundModel({ item, plain: "One sentence.", detail: "Two. Three." }).detail === "Two. Three."
    && F.foundModel({ item, plain: "One sentence.", detail: "Two. Three." }).plain === "One sentence.");
  check("no detail, a null one or an empty one is no Read more", F.foundModel({ item }).detail === null
    && F.foundModel({ item, detail: null }).detail === null && F.foundModel({ item, detail: "" }).detail === null);
  check("a finding with no owner row is sent by picking a scope", F.foundModel({ item, owner: null }).owner === null);
  check("a finding is sendable only when the source says so", F.foundModel({ item }).sendable === false);
  check("a card for another kind or id shape is dropped", F.foundModel({ item: { kind: "journal-entry", id: "0a1b2c3d4e5f" } }) === null
    && F.foundModel({ item: { kind: "qe-finding", id: "../x" } }) === null && F.foundModel(null) === null);
  const d = F.dispatchModel({ state: "needs_you", scope: "architect", heading: "architect needs you",
    needs: { text: "Changing what the docs promise is your call.", actions: [{ id: "say:0", label: "Change the docs", side_effect: true },
      { id: "reply", label: "Reply" }, { id: "say:1", label: "third" }] },
    actions: [{ id: "watch", label: "Watch the session", side_effect: false }, { id: "x" }], session: { id: "s-1" } });
  check("a dispatch record keeps the console's words", d.heading === "architect needs you" && d.needs.text.startsWith("Changing"));
  check("at most two needs-you answers as buttons, each with its side effect", d.needs.actions.length === 2
    && d.needs.actions.every((a) => a.side_effect && a.id !== "reply"));
  check("Reply is always offered while the session waits on him, as a link", d.needs.reply === true
    && F.dispatchModel({ state: "needs_you", needs: { text: "x", actions: [] } }).needs.reply === true);
  check("an answer is side-effecting even when the record does not say so",
    F.dispatchModel({ state: "needs_you", needs: { text: "x", actions: [{ id: "say:0", label: "Yes" }] } }).needs.actions[0].side_effect);
  check("the pull request is linked https only", F.dispatchModel({ state: "done", pr: { url: "https://github.com/o/r/pull/3" } }).pr
    === "https://github.com/o/r/pull/3" && F.dispatchModel({ state: "done", pr: { url: "http://x" } }).pr === null);
  check("an action without a label is dropped", d.actions.length === 1 && d.actions[0].id === "watch");
  check("a state that is not an enum word is not a class", F.dispatchModel({ state: "x\" onclick" }).state === "unknown");
  check("no record is no dispatch", F.dispatchModel(null) === null && F.dispatchModel({}) === null);
  check("only working and merging cards are asked about again", F.dispatchMoving({ state: "working" })
    && F.dispatchMoving({ state: "merging" }) && !F.dispatchMoving({ state: "fix_ready" }) && !F.dispatchMoving({ state: "needs_you" })
    && !F.dispatchMoving(null));
  const ev = F.evalModel("finding", { widget: "finding-v1", cards: [{ item, title: "t" }, { item: { kind: "qe-finding", id: "nope" } }] });
  check("a findings result keeps the cards it can draw, and its version for edit mode", ev.items.length === 1 && ev.foot === "finding-v1");
  check("a findings result carries the source's \"N more\" as sent, or null",
    F.evalModel("finding", { widget: "finding-v1", cards: [], more: "18 more" }).more === "18 more" && ev.more === null);
  check("a dispatch card's rank is the console's number, else null",
    F.dispatchModel({ state: "needs_you", rank: 0 }).rank === 0 && F.dispatchModel({ state: "done", rank: null }).rank === null
    && F.dispatchModel({ state: "working", rank: "0" }).rank === null && F.dispatchModel({ state: "working", rank: -1 }).rank === null);
  // The source's order is sendable first, then newest; a dispatch rank lifts a card above every found one.
  const order = F.foundOrder([{ n: "found-a", at: 0 }, { n: "working", rank: 1, at: 1 }, { n: "done", rank: null, at: 2 },
    { n: "needs-you", rank: 0, at: 3 }, { n: "found-b", at: 4 }, { n: "fix-ready", rank: 1, at: 5 }]).map((c) => c.n).join(",");
  check("needs you first, then the other dispatch states, then found cards, each in the source's order",
    order === "needs-you,working,fix-ready,found-a,done,found-b", order);
}

suite("board — the sandbox and the page policy");
{
  const code = stripComments(src);
  check("app frames are sandboxed to allow-scripts alone", /sandbox:\s*"allow-scripts"/.test(code));
  lacksMatch("nothing grants allow-same-origin", code, /allow-same-origin/);
  // The one markup written from a string is markdown.js's, which escapes every character
  // of its input before it writes a tag of its own (tests/js/markdown.test.mjs).
  const writes = code.match(/\.(inner|outer)HTML\s*=[^;]*|insertAdjacentHTML/g) || [];
  check("nothing writes markup from a string but the markdown renderer",
    writes.length === 1 && /^\.innerHTML\s*=\s*renderMarkdown\(/.test(writes[0]), JSON.stringify(writes));
  check("app frames send no referrer", /referrerpolicy:\s*"no-referrer"/.test(code));
  check("the page carries the CSP with frame-src 'self'",
    /http-equiv="Content-Security-Policy"[\s\S]*?frame-src 'self'/.test(html) && /script-src 'self';/.test(html));
  check("the host answers with targetOrigin \"*\" only to a registered window",
    /function post\(win, msg\)/.test(code) && /routeAppMessage\(apps, ev\.source, ev\.data\)/.test(code));
}

done();
