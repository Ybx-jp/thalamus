// The media module's decisions that are not the server's: how a turn's media is laid
// out, how the list groups it, and what a caption or a facts line says.
//
// The server decides what is media and which item it is drawn under; these functions
// only lay it out. The layout rules are the designer's (mockup "Console media — view
// and send"): one or two tiles at half width, three at a third, past three the third
// becomes "N more"; documents and pages as chips that lead with a type word.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { extractFunction, extractRegion, evaluate, suite, check, done } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(
  path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static/media.js"), "utf8");

const names = ["fmtSize", "fmtDuration", "fmtAgo", "missingWords", "mediaFacts", "mediaLayout",
               "filterCounts", "seqKey", "seqNum", "groupMedia", "viewable"];
const filters = extractRegion("const MEDIA_FILTERS", "function filterCounts", src);
const env = evaluate(filters + names.map((n) => extractFunction(n, src)).join("\n") + "\nconst FOLD_AT = 4;", names, {});
const { fmtSize, fmtDuration, fmtAgo, mediaFacts, mediaLayout, filterCounts, groupMedia, viewable } = env;

const pic = (m, extra = {}) => ({ m, type: "picture", word: "picture", name: `p${m}.png`, state: "ok", size: 1000, turn: 1, item: 10, ...extra });

suite("a turn's media is laid out the way the mockup draws it");
{
  const one = mediaLayout([pic(1)]);
  check("one tile sits at half width", one.tiles.length === 1 && one.cols === 2 && !one.more);
  const two = mediaLayout([pic(1), pic(2)]);
  check("two tiles sit at half width", two.tiles.length === 2 && two.cols === 2);
  const three = mediaLayout([pic(1), pic(2), pic(3)]);
  check("three sit at a third", three.tiles.length === 3 && three.cols === 3 && !three.more);
  const many = mediaLayout(Array.from({ length: 31 }, (_, i) => pic(i + 1)));
  check("past three, two tiles and 'N more' for the rest",
        many.tiles.length === 2 && many.more === 29 && many.cols === 3, JSON.stringify(many));
  const mixed = mediaLayout([
    { m: 1, type: "video", state: "ok" }, { m: 2, type: "pdf", state: "ok" },
    { m: 3, type: "document", word: "slides", state: "ok" }, { m: 4, type: "page", state: "ok" },
    { m: 5, type: "link", state: "ok" }, { m: 6, type: "video", state: "rendering" },
    { m: 7, type: "picture", state: "missing" }, { m: 8, type: "audio", state: "ok" },
  ]);
  check("a PDF gets a row of its own, not a tile", mixed.pdfs.map((e) => e.m).join() === "2");
  check("documents, pages and audio are chips", mixed.chips.map((e) => e.m).join() === "3,4,8");
  check("only a render still running is a card, whatever its type",
        mixed.cards.map((e) => e.m).join() === "6");
  check("a render that ended without its file is a missing tile, not a card",
        mixed.tiles.some((e) => e.m === 7));
  check("a link is never drawn", ![...mixed.tiles, ...mixed.pdfs, ...mixed.chips, ...mixed.cards].some((e) => e.m === 5));
  const missing = mediaLayout([pic(1, { state: "missing" })]);
  check("a missing picture is still a tile, so it can say it is missing", missing.tiles.length === 1);
}

suite("words, not codes");
{
  check("sizes read as the mockup writes them",
        fmtSize(410 * 1024) === "410 KB" && fmtSize(6.2 * 1024 * 1024) === "6.2 MB" &&
        fmtSize(1.9 * 1024 ** 3) === "1.9 GB" && fmtSize(12) === "12 B");
  check("lengths are m:ss, and h:mm:ss past an hour",
        fmtDuration(14) === "0:14" && fmtDuration(400) === "6:40" && fmtDuration(3725) === "1:02:05");
  const now = Date.parse("2026-11-29T00:00:00Z");
  check("ages are coarse", fmtAgo("2026-11-28T23:56:00Z", now) === "4 min ago" &&
        fmtAgo("2026-11-28T23:00:00Z", now) === "1 h ago" && fmtAgo("2026-11-28T00:00:00Z", now) === "yesterday");
  check("a picture's facts", mediaFacts(pic(1, { width: 1920, height: 1080, size: 410 * 1024 })) ===
        "picture · 1920 × 1080 · 410 KB");
  check("a video's facts, streamed when large",
        mediaFacts({ type: "video", word: "video", state: "ok", duration: 400, size: 1.9 * 1024 ** 3, streams: true }) ===
        "video · 6:40 · 1.9 GB · streams");
  check("a PDF counts its pages", mediaFacts({ type: "pdf", word: "PDF", state: "ok", pages: 3, size: 1.1 * 1024 * 1024 }) ===
        "PDF · 3 pages · 1.1 MB");
  check("a deck says there is no preview", mediaFacts({ type: "document", word: "slides", state: "ok", size: 2.4 * 1024 * 1024 }) ===
        "slides · 2.4 MB · no preview here");
  // One rule on every surface, by what the transcript proves: only a write that
  // succeeded says the file existed.
  check("a file a write made, now gone, is 'no longer at this path'",
        mediaFacts({ state: "missing", made: true }) === "no longer at this path");
  check("any other path not on disk is 'no file at this path'",
        mediaFacts({ state: "missing" }) === "no file at this path");
}

suite("the list");
{
  const items = [
    pic(40, { turn: 3, item: 30 }),
    ...Array.from({ length: 31 }, (_, i) => pic(39 - i, { turn: 2, item: 20 })),
    { m: 8, type: "document", word: "slides", state: "ok", turn: 2, item: 21 },
    { m: 7, type: "link", word: "link", state: "ok", turn: 1, item: 5 },
  ];
  const groups = groupMedia(items);
  check("grouped by turn, in the order given", groups.map((g) => g.turn).join() === "3,2,1");
  const turn2 = groups[1];
  check("a run of pictures from one item folds to one row", turn2.rows.length === 2 && turn2.rows[0].run.length === 31);
  check("a short run stays as rows", groupMedia([pic(1), pic(2)])[0].rows.every((r) => r.entry));
  const unrelated = ["c-check.png", "phone-8.png", "read-me.png", "phone-9-queued.png",
                     "desk.png", "phone-10-queued-goes-in.png"]
    .map((name, i) => pic(60 - i, { name, turn: 29, item: 70 }));
  check("six pictures from one item that are not a numbered sequence are six rows",
        groupMedia(unrelated)[0].rows.length === 6 && groupMedia(unrelated)[0].rows.every((r) => r.entry));
  const shots = Array.from({ length: 12 }, (_, i) => pic(90 - i, { name: `shot_${12 - i}.png`, item: 80 }));
  check("shot_1 … shot_12 is a sequence and folds", groupMedia(shots)[0].rows.length === 1);
  const split = [pic(6, { name: "frame-004.png" }), pic(5, { name: "frame-003.png" }),
                 pic(4, { name: "cover.png" }), pic(3, { name: "frame-002.png" }), pic(2, { name: "frame-001.png" })];
  const splitRows = groupMedia(split)[0].rows;
  check("a sequence split by another picture still folds, and the other is a row",
        splitRows.length === 2 && splitRows[0].run.length === 4 && splitRows[1].entry.name === "cover.png");
  check("a folded row holds its pictures by number, lowest first",
        splitRows[0].run.map((e) => e.name).join() === "frame-001.png,frame-002.png,frame-003.png,frame-004.png");
  const inter = [];
  for (let n = 4; n >= 1; n--) {
    inter.push(pic(100 + 2 * n, { name: `shot-${n}-thumb.png`, item: 90 }), pic(99 + 2 * n, { name: `shot-${n}.png`, item: 90 }));
  }
  const interRows = groupMedia(inter)[0].rows;
  check("interleaved sequences fold to a row each",
        interRows.length === 2 && interRows.every((r) => r.run && r.run.length === 4) &&
        interRows[0].run[0].name === "shot-1-thumb.png" && interRows[1].run[0].name === "shot-1.png");
  const gap = [10, 7, 3, 1].map((n, i) => pic(50 - i, { name: `f${n}.png` }));
  check("a gap in the numbering does not split a sequence", groupMedia(gap)[0].rows.length === 1);
  const twoItems = [pic(9, { name: "a1.png", item: 1 }), pic(8, { name: "a2.png", item: 1 }),
                    pic(7, { name: "a3.png", item: 2 }), pic(6, { name: "a4.png", item: 2 })];
  check("a pattern is gathered within one item only", groupMedia(twoItems)[0].rows.every((r) => r.entry));
  const counts = filterCounts(items);
  check("filter counts", counts.all === 34 && counts.pictures === 32 && counts.documents === 1 && counts.links === 1);
  const av = filterCounts([{ type: "video" }, { type: "audio" }, { type: "audio" }]);
  check("audio has its own filter and video does not count it", av.video === 1 && av.audio === 2);
  check("a session with no audio counts none, so its chip is not drawn", counts.audio === 0);
  check("the viewer steps over what it can show",
        viewable(pic(1)) && !viewable({ type: "document", state: "ok" }) && !viewable({ type: "link", state: "ok" }) &&
        !viewable(pic(1, { state: "missing" })));
}

done();
