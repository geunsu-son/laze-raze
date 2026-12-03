import { createElement, type ReactNode } from "react";

function inlineMarkdown(text: string): ReactNode[] {
  const pattern = /(\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|\*\*(.+?)\*\*|__(.+?)__|~~(.+?)~~|`([^`]+)`|\*([^*\n]+)\*|_([^_\n]+)_)/g;
  const nodes: ReactNode[] = [];
  let cursor = 0;
  for (const match of text.matchAll(pattern)) {
    const index = match.index ?? 0;
    if (index > cursor) nodes.push(text.slice(cursor, index));
    const key = `inline-${index}`;
    if (match[2] && match[3]) nodes.push(<a key={key} href={match[3]} target="_blank" rel="noreferrer">{match[2]}</a>);
    else if (match[4] || match[5]) nodes.push(<strong key={key}>{match[4] ?? match[5]}</strong>);
    else if (match[6]) nodes.push(<del key={key}>{match[6]}</del>);
    else if (match[7]) nodes.push(<code key={key}>{match[7]}</code>);
    else nodes.push(<em key={key}>{match[8] ?? match[9]}</em>);
    cursor = index + match[0].length;
  }
  if (cursor < text.length) nodes.push(text.slice(cursor));
  return nodes;
}

function tableCells(line: string) {
  return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
}

function isTableDivider(line: string) {
  return /^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?$/.test(line.trim());
}

function isBlockStart(lines: string[], index: number) {
  return /^\s*(#{1,6}\s|```|>|[-*_]\s*[-*_]\s*[-*_]|[-*+•]\s|\d+\.\s)/.test(lines[index]) || (lines[index].trim().startsWith("|") && isTableDivider(lines[index + 1] ?? ""));
}

export function MarkdownPreview({ value }: { value: string }) {
  const lines = value.replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) { index += 1; continue; }

    const heading = line.match(/^\s*(#{1,6})\s+(.+)$/);
    if (heading) {
      blocks.push(createElement(`h${heading[1].length}`, { key: index }, inlineMarkdown(heading[2])));
      index += 1;
      continue;
    }
    if (/^\s*([-*_])\1\1+\s*$/.test(line)) {
      blocks.push(<hr key={index} />);
      index += 1;
      continue;
    }
    if (/^\s*>/.test(line)) {
      const quote: string[] = [];
      while (index < lines.length && /^\s*>/.test(lines[index])) quote.push(lines[index++].replace(/^\s*>\s?/, ""));
      blocks.push(<blockquote key={index}><p>{inlineMarkdown(quote.join(" "))}</p></blockquote>);
      continue;
    }
    if (line.trim().startsWith("|") && isTableDivider(lines[index + 1] ?? "")) {
      const headers = tableCells(line);
      index += 2;
      const rows: string[][] = [];
      while (index < lines.length && lines[index].trim().startsWith("|")) rows.push(tableCells(lines[index++]));
      blocks.push(<div className="markdown-preview-table-wrap" key={index}><table><thead><tr>{headers.map((cell, cellIndex) => <th key={cellIndex}>{inlineMarkdown(cell)}</th>)}</tr></thead><tbody>{rows.map((row, rowIndex) => <tr key={rowIndex}>{headers.map((_, cellIndex) => <td key={cellIndex}>{inlineMarkdown(row[cellIndex] ?? "")}</td>)}</tr>)}</tbody></table></div>);
      continue;
    }
    if (/^\s*```/.test(line)) {
      index += 1;
      const code: string[] = [];
      while (index < lines.length && !/^\s*```/.test(lines[index])) code.push(lines[index++]);
      index += Number(index < lines.length);
      blocks.push(<pre key={index}><code>{code.join("\n")}</code></pre>);
      continue;
    }

    const listMatch = line.match(/^\s*(?:([-*+•])|(\d+)\.)\s+(.+)$/);
    if (listMatch) {
      const ordered = Boolean(listMatch[2]);
      const items: ReactNode[] = [];
      while (index < lines.length) {
        const item = lines[index].match(/^\s*(?:([-*+•])|(\d+)\.)\s+(.+)$/);
        if (!item || Boolean(item[2]) !== ordered) break;
        const task = item[3].match(/^\[([ xX])\]\s*(.*)$/);
        items.push(<li className={task ? "markdown-task-item" : undefined} key={index}>{task && <input type="checkbox" checked={task[1].toLowerCase() === "x"} readOnly aria-label={task[1].toLowerCase() === "x" ? "완료" : "미완료"} />}{inlineMarkdown(task ? task[2] : item[3])}</li>);
        index += 1;
      }
      blocks.push(ordered ? <ol key={index}>{items}</ol> : <ul key={index}>{items}</ul>);
      continue;
    }

    const paragraph = [line.trim()];
    index += 1;
    while (index < lines.length && lines[index].trim() && !isBlockStart(lines, index)) paragraph.push(lines[index++].trim());
    blocks.push(<p key={index}>{inlineMarkdown(paragraph.join(" "))}</p>);
  }

  return <div className="markdown-preview">{blocks.length ? blocks : <p className="empty-copy">미리보기할 메모가 없습니다.</p>}</div>;
}
