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
const many = { parts: [[9, "commands"], [1, "send message"], [1, "agent"]],
  all_parts: [[9, "commands"], [1, "send message"], [1, "agent"], [3, "reads"], [2, "penpot"]],
  more: 5, failed: 2, live: true };
const wordsOf = (ws) => ws.map((w) => w.text).join("");
check("closed: three kinds, then N more, then failures",
  wordsOf(lineWords(many, false)) ===
    "working · 9 commands · 1 send message · 1 agent · 5 more · 2 failed");
check("open: every kind in the same order, no more, failures last",
  wordsOf(lineWords(many, true)) ===
    "working · 9 commands · 1 send message · 1 agent · 3 reads · 2 penpot · 2 failed");
check("open draws counts and words apart, with no more term",
  lineWords(many, true).filter((w) => w.cls === "wl-n").length === 5 &&
  !lineWords(many, true).some((w) => w.text === " more"));
check("open without the full list keeps the closed words",
  lineText({ parts: [[1, "read"]], more: 3, failed: 0 }) ===
    wordsOf(lineWords({ parts: [[1, "read"]], more: 3, failed: 0 }, true)));
check("the details sheet's run text is the closed form",
  lineText(many) === "9 commands · 1 send message · 1 agent · 5 more · 2 failed");
check("a failure is a word, not only a dot",
  lineWords(done_).some((w) => w.cls === "wl-failed" && w.text === "1 failed"));
check("refused and unreviewed calls are counted apart, after failures",
  lineText({ parts: [[2, "edits"], [1, "command"]], more: 0, failed: 0, blocked: 1, not_run: 0 }) ===
    "2 edits · 1 command · 1 blocked" &&
  lineText({ parts: [[1, "read"]], more: 0, failed: 1, blocked: 1, not_run: 2 }) ===
    "1 read · 1 failed · 1 blocked · 2 not run");
check("blocked is drawn in its own class, never as failed",
  lineWords({ parts: [], more: 0, failed: 0, blocked: 1 }).some((w) => w.cls === "wl-blocked") &&
  !lineWords({ parts: [], more: 0, failed: 0, blocked: 1 }).some((w) => w.cls === "wl-failed"));
check("status words", callStatusWord({ status: "error" }) === "failed" &&
  callStatusWord({ status: "done" }) === "done" && callStatusWord({ status: "pending" }) === "running");

suite("after you send — echoes");
const { settleEchoes } = evaluate(
  ["normText", "settleEchoes"].map((n) => extractFunction(n, src)).join("\n") +
  "\nconst ECHO_TTL_S = 20;", ["settleEchoes"], {});
const now = Date.now() / 1000;
const st1 = { echoes: [{ text: "fix the  composer", at: now, failed: false }], queued: [] };
settleEchoes(st1, ["fix the composer\n\n[Image #1]"]);
check("the transcript's turn replaces the echo, whitespace aside", st1.echoes.length === 0);
const st2 = { echoes: [{ text: "and the tests", at: now, failed: false }],
              queued: [{ text: "and the tests", since: now }] };
settleEchoes(st2, []);
check("a queued entry replaces the echo", st2.echoes.length === 0);
const st3 = { echoes: [{ text: "x", at: now - 30, failed: false },
                       { text: "y", at: now - 30, failed: true },
                       { text: "z", at: now, failed: false }], queued: [] };
settleEchoes(st3, []);
check("an unmatched echo goes after its time; a failed one stays; a fresh one waits",
  st3.echoes.map((e) => e.text).join() === "y,z");
const st5 = { echoes: [{ text: "left there", at: now - 30, failed: true, kept: true }], queued: [] };
settleEchoes(st5, []);
check("one left in the session's input stays past its time", st5.echoes.length === 1);
settleEchoes(st5, ["left there"]);
check("and goes once the transcript has it", st5.echoes.length === 0);
const st4 = { echoes: [{ text: "same", at: now, failed: false },
                       { text: "same", at: now, failed: false }], queued: [] };
settleEchoes(st4, ["same"]);
check("one turn takes down one echo", st4.echoes.length === 1);

suite("background strip — a row's second line (designer, frame 13b)");
const bgNames = ["fmtSince", "bgSecond"];
const { fmtSince, bgSecond } =
  evaluate(bgNames.map((n) => extractFunction(n, src)).join("\n"), bgNames, {});
check("ago is coarse: seconds, minutes, hours",
  fmtSince(40) === "40s" && fmtSince(200) === "3m" && fmtSince(7300) === "2h");
check("a monitor with an event says how long ago",
  bgSecond({ kind: "monitor", last_event: 1000 }, 1180).text === "last event 3m ago");
check("a monitor with none says so",
  bgSecond({ kind: "monitor", last_event: null }, 1180).text === "no events yet");
const ag = bgSecond({ kind: "agent", name: "thalamus-qe", sub: "waiting on 2 shells of its own" }, 0);
check("an agent's line is its name and what its own transcript says",
  ag.name === "thalamus-qe" && ag.text === "waiting on 2 shells of its own");
check("an agent the server said nothing about has no second line, named or not",
  bgSecond({ kind: "agent" }, 0) === null &&
  bgSecond({ kind: "agent", name: "thalamus-qe" }, 0) === null);
check("a shell has no second line", bgSecond({ kind: "shell", sub: "x" }, 0) === null);

done();
