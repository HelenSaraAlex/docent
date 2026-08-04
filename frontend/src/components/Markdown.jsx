import React from "react";

/**
 * Minimal markdown renderer — enough for a SKILL.md preview, zero dependencies.
 *
 * Supports: YAML frontmatter (rendered as its own block, because judges want to
 * see it), ATX headings, pipe tables, unordered/ordered lists, blockquotes, fenced
 * code, horizontal rules, paragraphs, and inline `code` / **bold** / *italic*.
 * Anything else falls through as text. No HTML is ever injected —
 * dangerouslySetInnerHTML is deliberately not used anywhere in this app.
 */

export function inline(text, keyPrefix = "i") {
  const out = [];
  // Split on `code`, **bold**, *italic* / _italic_ — first match wins.
  const re = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*\n]+\*|_[^_\n]+_)/g;
  let last = 0;
  let m;
  let n = 0;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const tok = m[0];
    const key = `${keyPrefix}-${n++}`;
    if (tok.startsWith("`")) out.push(<code key={key}>{tok.slice(1, -1)}</code>);
    else if (tok.startsWith("**")) out.push(<strong key={key}>{tok.slice(2, -2)}</strong>);
    else out.push(<em key={key}>{tok.slice(1, -1)}</em>);
    last = m.index + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function splitRow(line) {
  return line.replace(/^\s*\|/, "").replace(/\|\s*$/, "").split("|").map((c) => c.trim());
}

const isDivider = (line) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);

export default function Markdown({ source = "" }) {
  const blocks = [];
  const lines = String(source).replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  let key = 0;

  // --- YAML frontmatter --------------------------------------------------- //
  if (lines[0]?.trim() === "---") {
    const end = lines.findIndex((l, idx) => idx > 0 && l.trim() === "---");
    if (end > 0) {
      blocks.push(
        <pre className="frontmatter" key={`fm-${key++}`}>{lines.slice(1, end).join("\n")}</pre>,
      );
      i = end + 1;
    }
  }

  while (i < lines.length) {
    const line = lines[i];

    if (!line.trim()) { i += 1; continue; }

    // fenced code
    if (/^\s*```/.test(line)) {
      const body = [];
      i += 1;
      while (i < lines.length && !/^\s*```/.test(lines[i])) body.push(lines[i++]);
      i += 1;
      blocks.push(<pre className="raw" key={`code-${key++}`}>{body.join("\n")}</pre>);
      continue;
    }

    // horizontal rule
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      blocks.push(<hr key={`hr-${key++}`} style={{ border: 0, borderTop: "1px solid var(--line)" }} />);
      i += 1;
      continue;
    }

    // heading
    const h = /^(#{1,6})\s+(.*)$/.exec(line);
    if (h) {
      const level = Math.min(h[1].length, 4);
      const Tag = `h${level}`;
      blocks.push(<Tag key={`h-${key++}`}>{inline(h[2], `h${key}`)}</Tag>);
      i += 1;
      continue;
    }

    // table: header row + divider
    if (line.includes("|") && isDivider(lines[i + 1] ?? "")) {
      const head = splitRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        rows.push(splitRow(lines[i++]));
      }
      blocks.push(
        <table key={`t-${key++}`}>
          <thead>
            <tr>{head.map((c, ci) => <th key={ci}>{inline(c, `th${ci}`)}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r, ri) => (
              <tr key={ri}>{r.map((c, ci) => <td key={ci}>{inline(c, `td${ri}-${ci}`)}</td>)}</tr>
            ))}
          </tbody>
        </table>,
      );
      continue;
    }

    // blockquote
    if (/^\s*>\s?/.test(line)) {
      const body = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        body.push(lines[i++].replace(/^\s*>\s?/, ""));
      }
      blocks.push(<blockquote key={`bq-${key++}`}>{inline(body.join(" "), `bq${key}`)}</blockquote>);
      continue;
    }

    // list (unordered or ordered); continuation lines are folded into the item
    const li = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(line);
    if (li) {
      const ordered = /\d/.test(li[2]);
      const items = [];
      while (i < lines.length) {
        const m2 = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(lines[i]);
        if (!m2) {
          // indented continuation of the previous bullet
          if (items.length && /^\s{2,}\S/.test(lines[i])) {
            items[items.length - 1] += ` ${lines[i].trim()}`;
            i += 1;
            continue;
          }
          break;
        }
        if (/\d/.test(m2[2]) !== ordered) break;
        items.push(m2[3]);
        i += 1;
      }
      const Tag = ordered ? "ol" : "ul";
      blocks.push(
        <Tag key={`l-${key++}`}>
          {items.map((it, idx) => <li key={idx}>{inline(it, `li${idx}`)}</li>)}
        </Tag>,
      );
      continue;
    }

    // paragraph
    const para = [];
    while (i < lines.length && lines[i].trim()
           && !/^(#{1,6}\s|\s*```|\s*>\s?)/.test(lines[i])
           && !/^(\s*)([-*+]|\d+[.)])\s+/.test(lines[i])
           && !(lines[i].includes("|") && isDivider(lines[i + 1] ?? ""))) {
      para.push(lines[i++]);
    }
    if (para.length) {
      blocks.push(<p key={`p-${key++}`}>{inline(para.join(" "), `p${key}`)}</p>);
    } else {
      i += 1;      // safety valve: never loop forever on an unhandled line
    }
  }

  return <div className="md">{blocks}</div>;
}
