// The console's scripts are classic scripts sharing one global scope, loaded in the
// order index.html names them. A top-level function declared in two of them is not an
// error: the later one silently replaces the earlier for every caller, including the
// earlier script's own. `media.js`'s `renderCard` once replaced a read-view renderer of
// the same name in `app.js`, and the cards it drew came out empty with no error
// anywhere. Every name a loaded script declares at top level is declared once.

import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { suite, check, done } from "./harness.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const STATIC = path.resolve(HERE, "../../packages/thalamus-console/src/thalamus_console/static");
const index = fs.readFileSync(path.join(STATIC, "index.html"), "utf8");
const scripts = [...index.matchAll(/<script src="([^"]+)"><\/script>/g)].map((m) => m[1]);

suite("globals — one declaration per name across the loaded scripts");
check("index.html loads more than one script", scripts.length > 1);
const owner = new Map();
const clashes = [];
for (const file of scripts) {
  const src = fs.readFileSync(path.join(STATIC, file), "utf8");
  for (const m of src.matchAll(/^(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(/gm)) {
    if (owner.has(m[1])) clashes.push(`${m[1]} (${owner.get(m[1])}, ${file})`);
    else owner.set(m[1], file);
  }
}
check(`no function is declared twice: ${clashes.join("; ") || "none"}`, clashes.length === 0);
done();
