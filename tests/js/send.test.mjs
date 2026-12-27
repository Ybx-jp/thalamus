// A send that fails is reported and what it carried is kept: back in the composer when
// that is still free, in the note when it is not.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { extractFunction, evaluate, suite, check, done, readApp } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATIC = path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static");
const media = fs.readFileSync(path.join(STATIC, "media.js"), "utf8");
const work = fs.readFileSync(path.join(STATIC, "work.js"), "utf8");

function node() {
  const n = {
    children: [], dataset: {}, textContent: "", on: {},
    appendChild(c) { c.parent = n; n.children.push(c); },
    append(...cs) { cs.forEach(n.appendChild); },
    remove() { n.parent.children.splice(n.parent.children.indexOf(n), 1); },
    setAttribute() {}, addEventListener(k, f) { n.on[k] = f; },
  };
  return n;
}
const textOf = (n) => [n.textContent, ...n.children.map(textOf)].filter(Boolean).join("\n");

function page({ readMode = false, text = "", files = [], answer }) {
  const els = { msg: { value: text }, sendNotes: node() };
  const tray = files.slice();
  const st = {};
  const src = ["post", "sendMessage", "putBack", "noteUnsent", "clearSendNotes", "sendEchoed"]
    .map((n) => extractFunction(n, readApp()))
    .concat(["trayBusy", "takeTray", "returnToTray"].map((n) => extractFunction(n, media)), extractFunction("normText", work)).join("\n");
  const env = evaluate(`let activeIdx = 3;\nconst go = (i) => { activeIdx = i; };\n${src}`,
    ["sendMessage", "post", "go"], {
      els, tray, readMode, windows: [{ index: 3, name: "qe" }, { index: 4, name: "dl" }],
      document: { createElement: node }, req: answer, readStateFor: () => st,
      renderRead() {}, renderTray() {}, autosize() {}, updateHints() {}, poll() {}, setTimeout() {},
      currentSuggestion: () => "", takeSuggestion() {},
      URL: { createObjectURL: () => "blob:new", revokeObjectURL() {} },
    });
  return { ...env, els, tray, st, notes: () => els.sendNotes.children.map(textOf) };
}
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise((r) => setImmediate(r)); };
const ok = async () => new Response("{}", { status: 200 });
const refused = async () => new Response('{"error":"unknown window"}', { status: 400 });
const bare500 = async () => new Response("oops", { status: 500 });
const keptThere = async () => new Response(
  '{"error":"not submitted: the message is still in the session\'s input","kept":true}', { status: 409 });
const silent = async () => { throw new TypeError("fetch failed"); };
const file = () => ({ name: "a.png", state: "ready", path: "/up/a.png", url: "blob:old", file: {} });

suite("a terminal-view send that fails");
for (const [name, answer, why] of [["the server's own reason", refused, "unknown window"],
  ["an error with no reason", bare500, "answered 500"], ["no answer", silent, "did not answer"]]) {
  const p = page({ text: "hello", answer });
  p.sendMessage();
  check(`${name}: the composer empties at once`, p.els.msg.value === "");
  await settle();
  check(`${name}: the text comes back`, p.els.msg.value === "hello");
  check(`${name}: the note names the session and why`,
    p.notes().length === 1 && p.notes()[0].includes("not sent to qe") && p.notes()[0].includes(why), p.notes().join());
}
{
  const p = page({ text: "hello", answer: ok });
  p.sendMessage(); await settle();
  check("a delivered one leaves no note and an empty composer", !p.notes().length && p.els.msg.value === "");
}

suite("a message that cannot go back is kept in the note");
for (const [name, move] of [["another window", (p) => p.go(4)],
  ["another message begun", (p) => { p.els.msg.value = "next"; }]]) {
  const p = page({ text: "hello", files: [file()], answer: silent });
  p.sendMessage(); move(p);
  const before = p.els.msg.value;
  await settle();
  check(`${name}: composer and tray are left alone`, p.els.msg.value === before && !p.tray.length);
  check(`${name}: the note holds the text and file name`,
    p.notes()[0].includes("hello") && p.notes()[0].includes("a.png"), p.notes().join());
  p.els.msg.value = "again"; p.sendMessage();
  check(`${name}: the next send does not clear it`, p.notes().length === 1);
}
{
  const p = page({ text: "hello", answer: silent });
  p.sendMessage(); await settle();
  p.sendMessage();
  check("the next send clears the note of a message that went back", !p.notes().length);
}

suite("attachments come back too");
for (const [name, opts] of [["read view, attachment only", { readMode: true }],
  ["read view, with text", { readMode: true, text: "look" }], ["terminal view", { text: "look" }]]) {
  const p = page({ ...opts, files: [file()], answer: bare500 });
  p.sendMessage();
  check(`${name}: the tray empties at once`, !p.tray.length);
  await settle();
  check(`${name}: the file is back with a live thumbnail`,
    p.tray.length === 1 && p.tray[0].path === "/up/a.png" && p.tray[0].url === "blob:new");
}
{
  const p = page({ readMode: true, text: "look", answer: silent });
  p.sendMessage(); await settle();
  check("a read-view text send is marked on its echo, not in a note",
    p.st.echoes[0].failed && !p.notes().length && p.els.msg.value === "look");
}
for (const [name, move] of [["another window", (p) => p.go(4)],
  ["another message begun", (p) => { p.els.msg.value = "next"; }]]) {
  const p = page({ readMode: true, text: "look", files: [file()], answer: bare500 });
  p.sendMessage(); move(p); await settle();
  check(`read view, ${name}: the echo is marked and the note holds text and file name`,
    p.st.echoes[0].failed && p.notes().length === 1 && p.notes()[0].includes("look") && p.notes()[0].includes("a.png"));
}

suite("a message the session kept in its own input is not put back");
for (const [name, opts] of [["terminal view", { text: "look" }],
  ["read view, attachment only", { readMode: true }]]) {
  const p = page({ ...opts, files: [file()], answer: keptThere });
  p.sendMessage(); await settle();
  check(`${name}: composer and tray stay empty`, p.els.msg.value === "" && !p.tray.length);
  check(`${name}: the note says where it is, not that it was not sent, and holds no copy`,
    p.notes().length === 1 && p.notes()[0].includes("qe") && p.notes()[0].includes("still in the session's input")
      && !p.notes()[0].includes("not sent") && !p.notes()[0].includes("a.png"), p.notes().join());
  p.els.msg.value = "next"; p.sendMessage();
  check(`${name}: the next send clears it`, !p.notes().length);
}
{
  const p = page({ readMode: true, text: "look", files: [file()], answer: keptThere });
  p.sendMessage(); await settle();
  check("read view, with text: marked kept on its echo, no note, nothing put back",
    p.st.echoes[0].failed && p.st.echoes[0].kept && !p.notes().length && p.els.msg.value === "" && !p.tray.length);
}

suite("sending the same text again takes down the copy marked not sent");
const marks = (p) => p.st.echoes.map((e) => `${e.text}:${e.failed}`).join();
for (const [name, second, after] of [["the retry lands", ok, "look:false"], ["the retry fails too", silent, "look:true"]]) {
  let answer = silent;
  const p = page({ readMode: true, text: "look", answer: (...a) => answer(...a) });
  p.sendMessage(); await settle();
  answer = second;
  p.sendMessage();
  check(`${name}: one copy, unmarked, while it is in flight`, marks(p) === "look:false", marks(p));
  await settle();
  check(`${name}: one copy, saying how the retry went`, marks(p) === after, marks(p));
}
{
  const p = page({ readMode: true, text: "look", answer: silent });
  p.sendMessage(); await settle();
  p.els.msg.value = "other"; p.sendMessage(); await settle();
  check("a different message leaves the failed one marked", marks(p) === "look:true,other:true", marks(p));
}
{
  const p = page({ readMode: true, text: "look", answer: keptThere });
  p.sendMessage(); await settle();
  p.els.msg.value = "look"; p.sendMessage();
  check("one kept in the session's input stays marked when its text is sent again",
    marks(p) === "look:true,look:false" && p.st.echoes[0].kept, marks(p));
}
done();
