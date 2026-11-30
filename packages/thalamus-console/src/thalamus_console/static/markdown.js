// Markdown to HTML, for every console page that shows text written as markdown: the
// roster's read view (app.js) and the board's pair widget (board.js). A classic script
// with no side effects at load, so a page includes it before the script that calls it.
"use strict";

// ---- Markdown ----
// The transcript carries Claude's own markdown, and the read view was delivering it
// as literal characters: a fence arrived as three backticks and a language name, `**`
// bracketed every emphasis. Rendering it is not decoration. A code block is the one
// thing in a turn that must *not* reflow — a wrapped shell command is a misread
// command — and prose is the one thing that must. A single `white-space` rule cannot
// serve both, which is why this projects to block elements rather than tuning the
// wrap; `.rd-prose` drops to `normal` and structure carries the line breaks.
//
// Escaping happens ONCE, at the top of `mdInline`, and every later pass runs over
// already-escaped text and injects only tags written here. That ordering is the whole
// safety argument, and it is load-bearing: transcript text is not the operator's own
// writing, it is whatever a tool printed, so no path may reach innerHTML with raw
// input. Link hrefs are restricted to http(s) and site-relative for the same reason —
// a `javascript:` URL in a tool result must stay inert text.
//
// The subset is deliberate: fences, inline code, headings, lists, quotes, rules,
// emphasis, links, pipe tables. Both fences must own their line — triple backticks
// mid-sentence are prose, not a block. The closing alternative is `(?![\s\S])`,
// absolute end of input, and NOT `$`: under /m, `$` matches end of *line*, which
// closes every block after its first line.
const MD_FENCE = /^ {0,3}```([A-Za-z0-9_+#.-]*)[ \t]*\n([\s\S]*?)(?:^ {0,3}```[ \t]*$|(?![\s\S]))/gm;

// A table is the one block whose meaning is positional: the column a cell sits in
// is what the cell says. So it renders as a real table and holds its columns, the
// way a code block holds its lines, and scrolls on its own axis — the page still
// never scrolls sideways. Reflowing the columns to fit 390px would preserve every
// character and lose the thing the characters were arranged to say.
//
// A table is claimed only on a header row *plus* a delimiter row directly beneath
// it with a matching cell count — GFM's rule, and the reason a lone `---` under a
// sentence is still a rule under a paragraph. Both rows must carry a real `|`, so
// single-column tables are written `| Name |`; without that, every paragraph
// followed by `---` becomes a one-column table.
const MD_TDELIM = /^ {0,3}[|\-: \t]*-[|\-: \t]*$/; // shape only; cells checked in mdTableAt
const MD_TCELL = /^:?-+:?$/;                       // one delimiter cell, alignment optional
const MD_TBAR = /(?:^|[^\\])\|/;                   // a pipe that isn't escaped as `\|`
const MD_TBULLET = /^\s*(?:[-*+]|\d+[.)])\s/;      // a bullet outranks a table row

function renderMarkdown(text) {
  // NUL is the placeholder sentinel below; it has no business in a transcript.
  const src = String(text == null ? "" : text).replace(/\r\n/g, "\n").replace(/\u0000/g, "");
  let out = "";
  let last = 0;
  let m;
  MD_FENCE.lastIndex = 0;
  while ((m = MD_FENCE.exec(src)) !== null) {
    if (m[0] === "") { MD_FENCE.lastIndex++; continue; }   // zero-width guard
    out += mdBlocks(src.slice(last, m.index));
    out += mdCode(m[1], m[2]);
    last = MD_FENCE.lastIndex;
  }
  return out + mdBlocks(src.slice(last));
}

// An unterminated fence is normal, not an error: a turn can be written while the
// block is still open, and showing the code is better than showing the backticks.
function mdCode(lang, code) {
  const label = lang
    ? `<div class="rd-code-lang">${escapeHtml(lang)}</div>`
    : "";
  return `<div class="rd-codewrap">${label}` +
         `<pre class="rd-code"><code>${escapeHtml(code.replace(/\n+$/, ""))}</code></pre></div>`;
}

// Cells split on unescaped pipes; `\|` is a literal pipe and never a border. The
// split runs before any inline pass, so a pipe inside backticks still ends a cell —
// that is GFM's ordering, and the fix a writer reaches for (`\|`) works here too.
// A leading or trailing bar is a border, not an empty column.
function mdCells(row) {
  const s = row.trim();
  const cells = [];
  let cur = "";
  for (let i = 0; i < s.length; i++) {
    if (s[i] === "\\" && s[i + 1] === "|") { cur += "|"; i++; continue; }
    if (s[i] === "|") { cells.push(cur); cur = ""; continue; }
    cur += s[i];
  }
  cells.push(cur);
  if (cells.length > 1 && s.startsWith("|") && !cells[0].trim()) cells.shift();
  if (cells.length > 1 && MD_TBAR.test(s) && s.endsWith("|") && !cells[cells.length - 1].trim()) cells.pop();
  return cells.map((c) => c.trim());
}

// Claim a table at `i` or return null — the caller keeps its line loop either way.
// The delimiter row must have exactly as many cells as the header: a row of dashes
// that happens to sit under a sentence is a rule, and a mismatch means whatever this
// is, it is not a table whose columns line up.
function mdTableAt(lines, i) {
  const head = lines[i], delim = lines[i + 1];
  if (delim == null || !MD_TBAR.test(head) || !MD_TBAR.test(delim)) return null;
  if (MD_TBULLET.test(head) || !MD_TDELIM.test(delim)) return null;
  const cols = mdCells(head);
  const spec = mdCells(delim);
  if (spec.length !== cols.length || !spec.every((c) => MD_TCELL.test(c))) return null;
  const rows = [];
  let end = i + 2;
  while (end < lines.length && lines[end].trim() && MD_TBAR.test(lines[end])
         && !MD_TBULLET.test(lines[end])) {
    rows.push(mdCells(lines[end]));
    end++;
  }
  return { html: mdTable(cols, spec, rows), end: end - 1 };
}

// Short rows are padded and long ones truncated to the header's width, because a
// ragged row would silently shift every cell after the gap into the wrong column.
function mdTable(cols, spec, rows) {
  const align = spec.map((c) =>
    c.endsWith(":") ? (c.startsWith(":") ? " rd-tc" : " rd-tr") : "");
  const cell = (tag, text, n) =>
    `<${tag} class="rd-td${align[n] || ""}">${mdInline(text || "")}</${tag}>`;
  const head = `<tr>${cols.map((c, n) => cell("th", c, n)).join("")}</tr>`;
  const body = rows.map((r) =>
    `<tr>${cols.map((_, n) => cell("td", r[n], n)).join("")}</tr>`).join("");
  return `<div class="rd-tablewrap"><table class="rd-table">` +
         `<thead>${head}</thead>` + (body ? `<tbody>${body}</tbody>` : "") +
         `</table></div>`;
}

// A list item's marker line: its indent, whether it is numbered and from what, and
// the column its text starts at — the column a child must reach to belong to it.
// CommonMark's rule (spec §5.2, list items): the content column is the marker's width
// plus the spaces after it, and a line indented to that column continues the item.
function mdMarker(line) {
  const m = /^( {0,3})([-*+]|(\d{1,9})[.)])( {1,4}|$)/.exec(line);
  if (!m) return null;
  const tag = m[3] !== undefined ? "ol" : "ul";
  return { tag, indent: m[1].length, start: tag === "ol" ? parseInt(m[3], 10) : 1,
           col: m[4] ? m[0].length : m[0].length + 1,
           rest: line.slice(m[0].length) };
}

// One list from line `i`, nested the way Claude Code draws it (designer, frame 12):
// a line indented to an item's text column is the item's (a wrapped line, a second
// paragraph after a blank line, or a child list); a blank line between two items of
// one list does not end it, so a numbered list keeps counting across it. A marker of
// the other kind at this level ends the list, as CommonMark has it. Each item's lines,
// out-dented by its text column, are rendered by `mdBlocks` again, which is what makes
// a child list a list inside its parent's <li>.
function mdListAt(lines, i) {
  const first = mdMarker(lines[i]);
  if (!first) return null;
  const items = [];
  let cur = null;
  let j = i;
  let blank = false;
  const indentOf = (s) => s.length - s.trimStart().length;
  while (j < lines.length) {
    const line = lines[j];
    const mk = mdMarker(line);
    // A rule outranks a bullet, as it does in `mdBlocks`: `- - -` is a line, not an item.
    if (cur && indentOf(line) < cur.col && /^ {0,3}([-*_])[ \t]*(?:\1[ \t]*){2,}$/.test(line)) break;
    if (mk && (!cur || mk.indent < cur.col)) {
      if (mk.tag !== first.tag) break;
      cur = { col: mk.col, lines: [mk.rest] };
      items.push(cur);
      blank = false;
      j++;
      continue;
    }
    if (!line.trim()) {
      let k = j + 1;
      while (k < lines.length && !lines[k].trim()) k++;
      if (k >= lines.length) break;
      const next = lines[k];
      const nk = mdMarker(next);
      if (indentOf(next) >= cur.col) {
        for (let n = j; n < k; n++) cur.lines.push("");
      } else if (!(nk && nk.tag === first.tag && nk.indent < cur.col)) {
        break;
      }
      blank = true;
      j = k;
      continue;
    }
    if (indentOf(line) >= cur.col) {
      cur.lines.push(line.slice(cur.col));
    } else if (!blank && indentOf(line) > 0) {
      // A wrapped line short of the text column still belongs to the item it wraps.
      cur.lines.push(line.trim());
    } else {
      break;
    }
    blank = false;
    j++;
  }
  // The item's own first paragraph is its text, not a <p> inside it; anything after
  // it (a child list, a second paragraph) keeps its block.
  const P = '<p class="rd-p">';
  const li = (item) => {
    let html = mdBlocks(item.lines.join("\n"));
    if (html.startsWith(P)) {
      const end = html.indexOf("</p>");
      html = html.slice(P.length, end) + html.slice(end + 4);
    }
    return `<li>${html}</li>`;
  };
  const start = first.tag === "ol" && first.start !== 1 ? ` start="${first.start}"` : "";
  return {
    html: `<${first.tag} class="rd-list"${start}>${items.map(li).join("")}</${first.tag}>`,
    end: j - 1,
  };
}

function mdBlocks(chunk) {
  if (!chunk) return "";
  const out = [];
  let para = [];
  let quote = [];
  const flushPara = () => {
    if (para.length) out.push(`<p class="rd-p">${mdInline(para.join("\n"))}</p>`);
    para = [];
  };
  const flushQuote = () => {
    if (quote.length) out.push(`<blockquote class="rd-quote">${mdInline(quote.join("\n"))}</blockquote>`);
    quote = [];
  };
  const flushAll = () => { flushPara(); flushQuote(); };

  // Indexed rather than for-of: a table and a list are blocks that cannot be read from
  // one line — a header row is prose until the delimiter row under it says otherwise,
  // and a list runs across blank lines — so the loop looks ahead and skips what it
  // consumed.
  const lines = chunk.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    let m;
    if (!line.trim()) { flushAll(); continue; }
    if ((m = /^ {0,3}(#{1,6})\s+(.*)$/.exec(line))) {
      flushAll();
      out.push(`<div class="rd-h rd-h${m[1].length}">${mdInline(m[2].trim())}</div>`);
    } else if (/^ {0,3}([-*_])[ \t]*(?:\1[ \t]*){2,}$/.test(line)) {
      flushAll();
      out.push('<hr class="rd-hr">');
    } else if ((m = /^ {0,3}>\s?(.*)$/.exec(line))) {
      flushPara();
      quote.push(m[1]);
    } else if ((m = mdTableAt(lines, i))) {
      // Ahead of the list branch, so a table may interrupt a paragraph the way GFM
      // allows; behind it by MD_TBULLET, so `- a | b` stays a bullet.
      flushAll();
      out.push(m.html);
      i = m.end;
    } else if ((m = mdListAt(lines, i))) {
      flushAll();
      out.push(m.html);
      i = m.end;
    } else {
      flushQuote();
      para.push(line);
    }
  }
  flushAll();
  return out.join("");
}

function mdInline(raw) {
  // Held spans are finished HTML parked behind a sentinel so later passes cannot
  // reach inside them — emphasis must not fire inside code, and linkify must not
  // re-wrap an anchor it already made.
  const holds = [];
  const hold = (html) => `\u0000${holds.push(html) - 1}\u0000`;
  let s = escapeHtml(raw);
  s = s.replace(/`([^`\n]+)`/g, (_, c) => hold(`<code class="rd-ic">${c}</code>`));
  s = s.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+|\/[^\s)]*)\)/g,
    (_, t, u) => hold(`<a href="${u}" target="_blank" rel="noopener noreferrer">${t}</a>`));
  s = s.replace(/(https?:\/\/[^\s<>"'()]+[^\s<>"'().,;:!?])/g,
    (u) => hold(`<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`));
  s = s.replace(/\*\*([^\s*][^*]*?)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");
  // Emphasis needs boundaries on both sides or `snake_case_name` and a bare `*`
  // in a glob become italics.
  s = s.replace(/(^|[\s(])[*_]([^\s*_][^*_]*?)[*_](?=[\s).,;:!?]|$)/g, "$1<em>$2</em>");
  s = s.replace(/\n/g, "<br>");
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => holds[+i]);
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
