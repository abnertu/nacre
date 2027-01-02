// A reply as rich text. The text is untrusted, so it must bring no tag.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const reply = vm.createContext({});
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), reply);

function html(source) {
  return Array.from(reply.blocks(source, "#112233"), (block) =>
    block.code ? `[code]${block.text}` : block.text,
  ).join("");
}

assert.equal(reply.toolName("notion_list_tasks"), "Notion: list tasks");
assert.equal(reply.toolName("search"), "Search");
// The name is untrusted too.
assert.equal(reply.toolName("a\u202eb_c"), "A\\u202eb: c");
assert.equal(reply.toolName("_"), "Tool");

// The tags that Reply.js writes itself.
const OWN =
  /<\/?(?:p|b|i|span)(?: style="[a-z0-9:;. -]*")?>|<br>|<a href="https?:\/\/[^"<>]*" style="color:#112233">|<\/a>/g;

const HOSTILE = [
  '<img src="https://example.org/pixel.png">',
  "![pixel](https://example.org/pixel.png)",
  "![pixel][1]\n\n[1]: https://example.org/pixel.png",
  "**<img src=x>** *<b onclick=x>* `<img src=x>` # <h1>",
  "- <img src=x>\n> <img src=x>\n## <img src=x>",
  '[label](https://example.org/"><img src=x>)',
  '[label](https://example.org/"><img/src=x>)',
  'https://example.org/"><img/src=x>',
  "[<img src=x>](https://example.org/)",
  "[file](file:///etc/passwd) [script](javascript:alert(1)) [data](data:text/html,x)",
  "&lt;img src=x&gt;",
];
for (const source of HOSTILE) {
  const rest = html(source).replace(OWN, "");
  assert.doesNotMatch(rest, /[<>]/, source);
}

assert.match(html("&lt;"), /&amp;lt;/);
assert.doesNotMatch(html("[file](file:///etc/passwd)"), /<a /);
for (const url of ["file:///etc/passwd", "javascript:x", "ftp://example.org", "https://a b", "-x"])
  assert.equal(reply.argument(url), "", url);

assert.match(html("See https://example.org/a."), /href="https:\/\/example\.org\/a"/);
assert.match(html("[Docs](https://example.org/a?b=1&c=2)"), /href="[^"]*b=1&amp;c=2"[^>]*>Docs</);
assert.match(html("**bold** and `a*b*c`"), /<b>bold<\/b> and <span[^>]*>a\*b\*c<\/span>/);
// A name in a sentence, and a multiplication, are no markup.
assert.match(html("find_task_by_id and 2 * 3 * 4"), /find_task_by_id and 2 \* 3 \* 4/);
assert.match(html("one\ntwo\n\nthree"), /one<br>two<\/p><p[^>]*>three/);

assert.equal(
  // biome-ignore lint/suspicious/noTemplateCurlyInString: systemd reads this form.
  reply.argument("https://example.org/?a=${HOME}&b=$HOME"),
  "https://example.org/?a=%24{HOME}&b=%24HOME",
);

// Code stays as it is, so a copy of it works.
assert.equal(
  html("```rust\nlet v = vec![1];\n  <T>\n```\n").replace(/^<p.*?<\/p>/, ""),
  "[code]let v = vec![1];\n  <T>",
);
// A model can stop at its limit inside a block.
assert.equal(html("```\nopen"), "[code]open");
assert.equal(html("| a | b |\n|---|---|\n| 1 | 2 |"), "[code]| a | b |\n|---|---|\n| 1 | 2 |");

// Text that hides or turns around what a person approves.
assert.equal(reply.visible("a\u202eb\u200bc\n週報"), "a\\u202eb\\u200bc\n週報");
assert.equal(reply.visible("a\u{e0041}😀"), "a\\u{e0041}😀");
assert.equal(
  reply.visible("\u00a0\u2003\u202f\u2800\ufff9\u{1bca0}\u{1d159}\u{1d173}\u{e0400}\u3000"),
  "\\u00a0\\u2003\\u202f\\u2800\\ufff9\\u{1bca0}\\u{1d159}\\u{1d173}\\u{e0400}\u3000",
);

// The time grows with the length only.
for (const part of ["[", "![", "`", "**a", "*a", "-", "|-", "> ", "http://"]) {
  const started = performance.now();
  html(part.repeat(100000));
  html(`${part.repeat(50000)}\nx|${part.repeat(50000)}x`);
  assert.ok(performance.now() - started < 5000, `slow: ${part}`);
}
