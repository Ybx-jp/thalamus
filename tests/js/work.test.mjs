// The work line's words and clocks, as the client prints what the server composed.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(
  path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static/work.js"), "utf8");
const names = ["fmtSpan", "callSpan", "lineWords", "lineText", "callStatusWord"];
const { fmtSpan, callSpan, lineWords, lineText, callStatusWord } =
  evaluate(names.map((n) => extractFunction(n, src)).join("\n"), names, {});

suite("work line — clocks");
check("seconds, minutes, hours as the mockup writes them",
  fmtSpan(41) === "41s" && fmtSpan(112) === "1m 52s" && fmtSpan(7500) === "2h 5m");
check("a call under a second shows no time", callSpan({ start: 10, end: 10.4 }, 0) === "");
check("a finished call shows its own span", callSpan({ start: 10, end: 24 }, 0) === "14s");
check("an open call runs to now", callSpan({ start: 10, end: null }, 16) === "6s");

suite("work line — words");
const done_ = { parts: [[2, "edits"], [2, "commands"]], more: 0, failed: 1, live: false };
check("finished: counts, then failures as a word",
  lineText(done_) === "2 edits · 2 commands · 1 failed");
const live = lineWords({ parts: [[1, "edit"]], more: 0, failed: 0, live: true });
check("working leads a live line", live[0].text === "working" && live[0].cls === "wl-working");
check("numbers and words are drawn apart",
  live.some((w) => w.cls === "wl-n" && w.text === "1") && live.some((w) => w.cls === "wl-w"));
check("the rest are counted as N more",
  lineText({ parts: [[1, "read"]], more: 3, failed: 0 }) === "1 read · 3 more");
check("a failure is a word, not only a dot",
  lineWords(done_).some((w) => w.cls === "wl-failed" && w.text === "1 failed"));
check("status words", callStatusWord({ status: "error" }) === "failed" &&
  callStatusWord({ status: "done" }) === "done" && callStatusWord({ status: "pending" }) === "running");

done();
