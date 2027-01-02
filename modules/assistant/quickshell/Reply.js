// The Markdown of a reply as blocks for the panel. Pure, so QML and the node
// tests share it. The Markdown reader of Qt loads images and takes HTML, and the
// text of a model is untrusted. So this file escapes all text and writes each
// tag itself: no image, and links for http and https only.

// Marks of one reply that become tags. The time of the layout grows with the
// square of the tags in one paragraph.
var MARK_LIMIT = 2000;

// A bound on each repeat keeps the time linear for any text.
var INLINE = [
  "`([^`\\n]{1,2000})`",
  "!?\\[([^\\[\\]\\n]{1,500})\\]\\(([^()\\s]{1,2000})\\)",
  "(https?://[^\\s<>\"'`()\\[\\]，。、；：！？（）「」]{1,2000})",
  "\\*\\*([^*\\n]{1,2000})\\*\\*",
  "\\*([^*\\s][^*\\n]{0,2000})\\*",
].join("|");

// The first and the last code of each range of characters that show nothing, or
// that turn the order around, or that look like a space. The wide space of
// Chinese text, 0x3000, is none of them. A lone half of a pair shows no text.
var HIDDEN = [
  [0x00, 0x09],
  [0x0b, 0x1f],
  [0x7f, 0xa0],
  [0xad, 0xad],
  [0x034f, 0x034f],
  [0x061c, 0x061c],
  [0x115f, 0x1160],
  [0x1680, 0x1680],
  [0x17b4, 0x17b5],
  [0x180b, 0x180f],
  [0x2000, 0x200f],
  [0x2028, 0x202f],
  [0x205f, 0x206f],
  [0x2800, 0x2800],
  [0x3164, 0x3164],
  [0xd800, 0xdfff],
  [0xfe00, 0xfe0f],
  [0xfeff, 0xfeff],
  [0xffa0, 0xffa0],
  [0xfff0, 0xfffb],
  [0x1bca0, 0x1bca3],
  [0x1d159, 0x1d159],
  [0x1d173, 0x1d17a],
  [0xe0000, 0xe0fff],
];

function isWebLink(url) {
  return /^https?:\/\/[^\s]+$/i.test(url);
}

// The argument that opens a link, or "" for a text that is no web link. systemd
// puts a variable of the environment in the place of `${NAME}`, so a link could
// carry one away.
function argument(url) {
  return isWebLink(url) ? url.replace(/\$/g, "%24") : "";
}

function escaped(text) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function isHidden(code) {
  return HIDDEN.some(([first, last]) => code >= first && code <= last);
}

// The text with its hidden characters as escapes. A person decides about it.
function visible(text) {
  let result = "";
  for (const character of text) {
    const code = character.codePointAt(0);
    const hex = code.toString(16).padStart(4, "0");
    if (!isHidden(code)) result += character;
    else result += code > 0xffff ? `\\u{${hex}}` : `\\u${hex}`;
  }

  return result;
}

// `notion_list_tasks` as "Notion: list tasks". The first word of a name is the
// plugin of the tool.
function toolName(name) {
  const [plugin, ...action] = visible(name).split("_").filter(Boolean);
  if (plugin === undefined) return "Tool";

  const title = plugin[0].toUpperCase() + plugin.slice(1);

  return action.length > 0 ? `${title}: ${action.join(" ")}` : title;
}

function link(url, label, color) {
  return `<a href="${escaped(url)}" style="color:${color}">${label}</a>`;
}

function inline(text, color, marks) {
  // The engine of QML has no matchAll, and a call in the loop needs its own place.
  const pattern = new RegExp(INLINE, "g");
  let html = "";
  let end = 0;
  for (let match = pattern.exec(text); match !== null; match = pattern.exec(text)) {
    if (marks.left-- <= 0) break;

    const [all, code, label, target, url, strong, soft] = match;
    html += escaped(text.slice(end, match.index));
    end = match.index + all.length;
    if (code !== undefined) html += `<span style="font-family:monospace">${escaped(code)}</span>`;
    else if (label !== undefined)
      html += isWebLink(target) ? link(target, escaped(label), color) : escaped(all);
    else if (url !== undefined) {
      // The end of the sentence is no part of the address.
      const address = url.replace(/[.,;:!?*]+$/, "");
      html += link(address, escaped(address), color) + escaped(url.slice(address.length));
    } else if (strong !== undefined) html += `<b>${inline(strong, color, marks)}</b>`;
    else html += `<i>${inline(soft, color, marks)}</i>`;
  }

  return html + escaped(text.slice(end));
}

function paragraph(text, style) {
  return `<p style="margin-top:0;margin-bottom:6px;${style}">${text}</p>`;
}

function textHtml(lines, color, marks) {
  const parts = [];
  let open = [];

  function close() {
    if (open.length > 0) parts.push(paragraph(open.join("<br>"), ""));

    open = [];
  }

  for (const line of lines) {
    const heading = /^ {0,3}#{1,6} +(.*)$/.exec(line);
    const item = /^( {0,40})(?:[-*+]|(\d{1,9}[.)])) +(.*)$/.exec(line);
    const quote = /^ {0,3}> ?(.*)$/.exec(line);
    if (heading) {
      close();
      parts.push(paragraph(`<b>${inline(heading[1], color, marks)}</b>`, "margin-top:4px;"));
    } else if (item) {
      close();
      const left = 18 + item[1].length * 8;
      const mark = item[2] ?? "•";
      parts.push(
        paragraph(
          `${mark} ${inline(item[3], color, marks)}`,
          `margin-left:${left}px;text-indent:-14px;margin-bottom:2px;`,
        ),
      );
    } else if (quote) {
      close();
      parts.push(paragraph(`<i>${inline(quote[1], color, marks)}</i>`, "margin-left:14px;"));
    } else if (line.trim() === "") {
      close();
    } else {
      open.push(inline(line, color, marks));
    }
  }

  close();

  return parts.join("");
}

// The line between the head and the rows of a table.
function isRule(line) {
  return line?.includes("-") && /^[\s|:-]+$/.test(line);
}

// A list of { code, text }. `text` is HTML, or the plain source with `code`.
function blocks(source, color) {
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  const marks = { left: MARK_LIMIT };
  const result = [];
  let prose = [];

  function close() {
    const html = textHtml(prose, color, marks);
    if (html !== "") result.push({ code: false, text: html });

    prose = [];
  }

  for (let index = 0; index < lines.length; index++) {
    const fence = /^ {0,12}(```+|~~~+)[^`]*$/.exec(lines[index]);
    if (fence) {
      close();
      const code = [];
      const end = lines[index].trim()[0].repeat(fence[1].length);
      for (index++; index < lines.length && !lines[index].trim().startsWith(end); index++)
        code.push(lines[index]);

      result.push({ code: true, text: code.join("\n") });
    } else if (lines[index].includes("|") && isRule(lines[index + 1])) {
      // The columns of a table line up in its source.
      close();
      const rows = [];
      for (; index < lines.length && lines[index].includes("|"); index++) rows.push(lines[index]);

      index--;
      result.push({ code: true, text: rows.join("\n") });
    } else {
      prose.push(lines[index]);
    }
  }

  close();

  return result;
}
