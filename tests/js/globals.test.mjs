// The console's scripts are classic scripts sharing one global scope per page, loaded in
// the order each page names them. A top-level function declared in two of them is not an
// error: the later one silently replaces the earlier for every caller, including the
// earlier script's own. `media.js`'s `renderCard` once replaced a read-view renderer of
// the same name in `app.js`, and the cards it drew came out empty with no error anywhere;
// `board.js`'s `findingSheet` replaced `surface.js`'s on the board, and the rating inbox's
// sheet opened empty. A top-level `const`, `let` or `class` declared twice is a load-time
// SyntaxError that keeps the later script from running at all. So on every page, every
// name a loaded script declares at top level is declared once.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { suite, check, done } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATIC = path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static");
const PAGES = fs.readdirSync(STATIC).filter((f) => f.endsWith(".html")).sort();
// Declarations at column 0 are the top-level ones in this codebase's style (nested code is
// indented); a line-start match is what extractFunction relies on too.
const DECL = /^(?:(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(|(?:const|let|var|class)\s+([A-Za-z_$][\w$]*))/gm;

suite("globals — one declaration per name across each page's scripts");
check("the board, jobs and console pages are all checked",
  ["board.html", "index.html", "jobs.html"].every((p) => PAGES.includes(p)));
for (const page of PAGES) {
  const html = fs.readFileSync(path.join(STATIC, page), "utf8");
  // Every script the page runs, in its order: a file by name, an inline one by position.
  const scripts = [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)].map((m, i) => {
    const src = /\bsrc="([^"]+)"/.exec(m[1]);
    return src ? { file: src[1], text: fs.readFileSync(path.join(STATIC, src[1]), "utf8") }
      : { file: `${page} inline #${i + 1}`, text: m[2] };
  });
  if (scripts.length < 2) continue;
  const owner = new Map();
  const clashes = [];
  for (const { file, text: src } of scripts) {
    for (const m of src.matchAll(DECL)) {
      const name = m[1] || m[2];
      if (owner.has(name) && owner.get(name) !== file) clashes.push(`${name} (${owner.get(name)}, ${file})`);
      else owner.set(name, file);
    }
  }
  check(`${page}: no top-level name is declared in two scripts: ${clashes.join("; ") || "none"}`, clashes.length === 0);
}
done();
