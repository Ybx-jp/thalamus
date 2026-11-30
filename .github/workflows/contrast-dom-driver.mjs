// Drives tests/js/contrast-dom.js across the console's views and reports per view.
//
// The walker measures what is on screen, so coverage is per view and a clean report is
// a claim about the views actually rendered. This drives each view, states its element
// count with its verdict, and treats a view that rendered too little as a failure —
// because zero failures over zero elements reads exactly like a passing surface.
//
// Two checks, one per question. `reached` asks the page whether the view is the one on
// screen, and fails a view that did not open. `minElements` is a floor on the
// denominator: it fails a view that opened but rendered too little text for a clean
// report to mean anything. A count cannot stand in for `reached`, because an opened row
// renders fewer text elements than the roster it replaced.

import { readFileSync } from "node:fs";
import { chromium } from "playwright";

const BASE = "http://127.0.0.1:8378/";
const WALKER = readFileSync("tests/js/contrast-dom.js", "utf8");
const STRICT = process.env.STRICT_VIEWS !== "false";

/** Each view, how to reach it, how the page shows it was reached, and the least text it
 * may render and still count as rendered. `reached` runs in the page and returns null,
 * or the reason the view on screen is not this one. */
const VIEWS = [
  {
    name: "roster",
    minElements: 15,
    open: async () => {},
    reached: () => document.body.dataset.view === "session"
      ? "body[data-view] is \"session\"" : null,
  },
  {
    name: "opened-row",
    minElements: 15,
    // Opening a row is what paints `--panel` under text and puts chips on `--panel-hi`,
    // which is where the two tightest pairs on this surface live.
    open: async (page) => {
      await page.locator(".srow, .chan-tab").first().click({ timeout: 5000 });
      await page.waitForTimeout(600);
    },
    reached: () => document.body.dataset.view !== "session"
      ? `body[data-view] is ${JSON.stringify(document.body.dataset.view ?? null)}` : null,
  },
  {
    name: "read-view",
    minElements: 15,
    // The view the first manual run never measured, and the one the compounding
    // defect lived in: `.rd-side` x `.rd-thinking` x `.rd-name` is reachable only
    // where a subagent's tool calls are rendered.
    // Two steps, because the loop re-`goto`s before every view: this one starts on
    // the roster like the others and has to reach the read view on its own. The
    // toggle lives in `#composer`, which is `display: none` until a row is open —
    // measured on the live console, where it is 0x0 with a null offsetParent on the
    // roster and 49x27 once a row is opened.
    //
    // `#view-toggle` by id, not `.viewcap` by class: `.first()` on a shared class
    // resolves to whichever element ships earliest in index.html, which is not a
    // property this walker should be depending on.
    //
    // No `if (count())` guard around either click: failing to reach the view is
    // this walker failing at the one thing it exists for, and skipping silently
    // would open the same hole one level up.
    open: async (page) => {
      await page.locator(".srow, .chan-tab").first().click({ timeout: 5000 });
      await page.waitForTimeout(600);
      await page.locator("#view-toggle").click({ timeout: 5000 });
      await page.waitForTimeout(800);
    },
    // The toggle flips a mode kept in localStorage, so a click from a page that already
    // started in read mode lands on the terminal; this checks where it landed.
    reached: () => {
      if (document.body.dataset.view !== "session") return "no row is open";
      if (document.getElementById("read").hidden) return "#read is hidden";
      if (!document.getElementById("screen").hidden) return "#screen is showing";
      return null;
    },
  },
];

const problems = [];
const summary = [];

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 430, height: 932 } });

page.on("console", (m) => {
  if (m.type() === "error") problems.push(`page console error: ${m.text()}`);
});

for (const view of VIEWS) {
  await page.goto(BASE, { waitUntil: "networkidle" });
  await page.waitForTimeout(800);

  try {
    await view.open(page);
  } catch (e) {
    problems.push(`${view.name}: could not be opened — ${e.message.split("\n")[0]}`);
    summary.push({ view: view.name, measured: 0, failures: "not opened" });
    continue;
  }

  const off = await page.evaluate(view.reached);
  if (off) {
    problems.push(`${view.name}: not the view on screen after opening it — ${off}`);
    summary.push({ view: view.name, measured: 0, failures: "not reached" });
    continue;
  }

  await page.addScriptTag({ content: WALKER });

  // The self-check first, always. A clean report from a broken checker is the most
  // expensive output here, and the checker has two documented ways to be silently
  // wrong: reading a transparent background as opaque, and failing to compound
  // `opacity` down the ancestor chain.
  const selfCheck = await page.evaluate(() => window.contrastSelfCheck());
  if (selfCheck.length) {
    problems.push(`${view.name}: the checker itself is wrong — ${selfCheck.join("; ")}`);
    summary.push({ view: view.name, measured: 0, failures: "checker unsound" });
    continue;
  }

  const measured = await page.evaluate(() => window.contrastMeasured());
  const failures = await page.evaluate(() => window.contrastReport());

  await page.screenshot({ path: `/tmp/contrast-${view.name}.png`, fullPage: true });

  // The denominator assertion. A view that rendered nothing produces an empty failure
  // list, which is the same output a flawless view produces.
  if (measured < view.minElements) {
    const note =
      `${view.name}: measured ${measured} text elements, below the floor of ` +
      `${view.minElements} — a clean report over this few is not evidence the view ` +
      `is legible`;
    if (STRICT) problems.push(note);
    else console.log(`WARNING ${note}`);
  }

  for (const f of failures) {
    problems.push(
      `${view.name}: ${f.ratio}:1 (floor ${f.floor}) at ${f.where} — "${f.text}"` +
      (f.effectiveAlpha < 1 ? `  [effective alpha ${f.effectiveAlpha}]` : ""));
  }

  summary.push({ view: view.name, measured, failures: failures.length });
}

await browser.close();

console.log("\n--- coverage, stated with every verdict ---");
for (const row of summary) {
  console.log(`  ${String(row.view).padEnd(12)} measured=${String(row.measured).padEnd(5)} failures=${row.failures}`);
}
const total = summary.reduce((n, r) => n + (Number(r.measured) || 0), 0);
console.log(`  total elements measured across ${summary.length} views: ${total}`);

if (problems.length) {
  console.log("\n--- problems ---");
  for (const p of problems) console.log(`  ${p}`);
  console.log(`\n${problems.length} problem(s).`);
  process.exit(1);
}

console.log(`\nno element below floor, over ${total} measured. Coverage is these ` +
            `${summary.length} views and no others.`);
