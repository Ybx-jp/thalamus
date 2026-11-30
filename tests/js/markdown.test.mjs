// The read view renders the markdown a turn was written in. Two properties matter
// beyond "does it look right": a code block must not reflow (a wrapped shell
// command is a misread shell command), and nothing in a transcript may reach
// innerHTML unescaped — the text is whatever a tool printed, not what the operator
// typed.

import {
  readMarkdown, extractFunction, extractRegion, evaluate,
  suite, check, contains, lacks, done,
} from "./harness.mjs";

const src = readMarkdown();
// `escapeHtml` is extracted like every other renderer here rather than supplied as a
// closure global. A copy of it living in the test harness is a copy that can drift, and
// a copy that has drifted asserts a behaviour the console does not have — the escaping
// these tests are about would then be untested by construction (#222).
const parts = [
  extractRegion("const MD_FENCE", "\nfunction renderMarkdown", src),
  extractFunction("escapeHtml", src),
  extractFunction("renderMarkdown", src),
  extractFunction("mdCode", src),
  extractFunction("mdCells", src),
  extractFunction("mdTableAt", src),
  extractFunction("mdTable", src),
  extractFunction("mdMarker", src),
  extractFunction("mdListAt", src),
  extractFunction("mdBlocks", src),
  extractFunction("mdInline", src),
].join("\n");
const { renderMarkdown: md } = evaluate(parts, ["renderMarkdown"]);

suite("markdown — block rendering");
contains("fenced code carries its language", md("```python\nx = 1\n```"),
  '<div class="rd-code-lang">python</div>');
contains("a multi-line block keeps every line", md("```\none\ntwo\nthree\n```"),
  "one\ntwo\nthree");
contains("inline code", md("use `git add -A` now"), '<code class="rd-ic">git add -A</code>');
contains("heading", md("## Title here"), '<div class="rd-h rd-h2">Title here</div>');
contains("unordered list", md("- one\n- two"),
  '<ul class="rd-list"><li>one</li><li>two</li></ul>');
contains("ordered list", md("1. one\n2. two"),
  '<ol class="rd-list"><li>one</li><li>two</li></ol>');
contains("block quote", md("> quoted"), '<blockquote class="rd-quote">quoted</blockquote>');
contains("horizontal rule", md("---"), '<hr class="rd-hr">');
contains("paragraph", md("hello world"), '<p class="rd-p">hello world</p>');
contains("bold", md("this is **very** bad"), "<strong>very</strong>");
contains("italic", md("this is *very* bad"), "<em>very</em>");
contains("markdown link", md("[docs](https://x.io/a)"), '<a href="https://x.io/a"');
contains("bare url", md("see https://x.io/a now"), '<a href="https://x.io/a"');
check("empty input renders nothing", md("") === "");

suite("markdown — a code block is not prose");
check("two blocks stay two blocks",
  (md("```\na\n```\ntext\n```\nb\n```").match(/rd-codewrap/g) || []).length === 2);
contains("prose between blocks survives", md("```\na\n```\nmiddle\n```\nb\n```"), "middle");
lacks("backticks mid-sentence are not a fence", md("use ``` for fences"), "rd-codewrap");
contains("an unterminated fence still shows its code", md("```js\nlet a = 1"), "let a = 1");
contains("markup inside a block stays literal", md("```\n**not bold**\n```"), "**not bold**");
lacks("emphasis never fires inside inline code", md("`a * b * c`"), "<em>");

suite("markdown — pipe tables");
const TBL = "| Name | Count |\n| --- | ---: |\n| alpha | 3 |\n| beta | 12 |";
contains("a table renders as a table", md(TBL), '<table class="rd-table">');
contains("the header row is a header", md(TBL), "<thead>");
check("every body row lands", (md(TBL).match(/<tr>/g) || []).length === 3);
contains("a cell keeps its text", md(TBL), ">alpha<");
contains("right alignment comes from the delimiter", md(TBL), 'class="rd-td rd-tr"');
contains("centre alignment comes from the delimiter",
  md("| a |\n| :-: |\n| x |"), 'class="rd-td rd-tc"');
contains("borderless pipes still make a table", md("a | b\n--- | ---\n1 | 2"),
  '<table class="rd-table">');
check("cells are inline-rendered",
  md("| a |\n| --- |\n| `x` |").includes('<code class="rd-ic">x</code>'));
check("a short row is padded to the header width",
  (md("| a | b |\n| --- | --- |\n| 1 |").match(/<td/g) || []).length === 2);
check("an escaped pipe is one cell, not two",
  (md("| a | b |\n| --- | --- |\n| x \\| y | z |").match(/<td/g) || []).length === 2);
contains("an escaped pipe survives as a pipe", md("| a |\n| --- |\n| x \\| y |"), "x | y");
lacks("a rule under a sentence is still a rule", md("text\n---"), "rd-table");
lacks("a dash row with no pipes is not a delimiter", md("a | b\n---\n1 | 2"), "rd-table");
lacks("a delimiter of the wrong width is not a table",
  md("| a | b |\n| --- |\n| 1 | 2 |"), "rd-table");
lacks("a bullet containing a pipe stays a bullet",
  md("- a | b\n- --- | ---"), "rd-table");
contains("prose before a table survives", md("intro\n\n" + TBL), "<p class=\"rd-p\">intro</p>");
contains("prose after a table survives", md(TBL + "\n\noutro"), "outro");
lacks("a pipe table inside a fence stays literal",
  md("```\n| a |\n| --- |\n```"), "rd-table");

suite("markdown — untrusted text");
lacks("script tags are escaped", md("<script>alert(1)</script>"), "<script>");
lacks("html inside a code block is escaped", md("```\n<img onerror=x>\n```"), "<img");
lacks("attribute injection via inline code", md('`" onmouseover="evil()`'), 'onmouseover="evil');
check("javascript: link stays inert text",
  !md("[x](javascript:alert(1))").includes("<a ") &&
  md("[x](javascript:alert(1))").includes("[x](javascript:"));
check("data: link stays inert text", !md("[x](data:text/html,<b>)").includes("<a "));
contains("site-relative links are allowed", md("[x](/console/)"), '<a href="/console/"');

suite("markdown — regressions");
contains("digits are not eaten by the hold sentinel", md("the 5 things and 12 more"),
  "the 5 things and 12 more");
lacks("snake_case is not italicised", md("call read_page_now here"), "<em>");
check("a bare url is linked exactly once",
  (md("https://x.io/a").match(/<a /g) || []).length === 1);
check("a wrapped list item stays in its bullet",
  md("- one\n  continued\n- two").includes("one<br>continued"));
lacks("html in a table cell is escaped",
  md("| a |\n| --- |\n| <img onerror=x> |"), "<img");
check("a table row is not eaten by the list that precedes it",
  md("- bullet\n\n| a | b |\n| --- | --- |\n| 1 | 2 |").includes("<table"));

suite("markdown — lists nested the way Claude Code draws them");
contains("an item indented to its parent's text is its child",
  md("- parent\n  - child\n  - child two\n- sibling"),
  '<ul class="rd-list"><li>parent<ul class="rd-list"><li>child</li><li>child two</li></ul>' +
  '</li><li>sibling</li></ul>');
contains("bullets and numbers nest inside each other",
  md("1. first\n   - a\n   - b\n2. second"),
  '<ol class="rd-list"><li>first<ul class="rd-list"><li>a</li><li>b</li></ul></li>' +
  '<li>second</li></ol>');
contains("three levels",
  md("- a\n  - b\n    - c"),
  '<li>a<ul class="rd-list"><li>b<ul class="rd-list"><li>c</li></ul></li></ul></li>');
contains("a numbered list keeps counting across a blank line",
  md("1. one\n\n2. two\n\n3. three"),
  '<ol class="rd-list"><li>one</li><li>two</li><li>three</li></ol>');
contains("a numbered list starts from the source's number",
  md("3. three\n4. four"), '<ol class="rd-list" start="3"><li>three</li><li>four</li></ol>');
contains("text after a blank line at the item's column is its second paragraph",
  md("1. first\n\n   more about first\n2. second"),
  '<li>first<p class="rd-p">more about first</p></li><li>second</li>');
contains("a list then prose after a blank line ends the list",
  md("- a\n- b\n\nAfter."), '</ul><p class="rd-p">After.</p>');
contains("a marker of the other kind at the same level starts a new list",
  md("- a\n1. b"), '<ul class="rd-list"><li>a</li></ul><ol class="rd-list"><li>b</li></ol>');
contains("a rule after a list is a rule", md("- a\n- - -"), '<hr class="rd-hr">');
lacks("a child is not flattened into a sibling",
  md("- parent\n  - child"), "<li>parent</li><li>child</li>");

done();
