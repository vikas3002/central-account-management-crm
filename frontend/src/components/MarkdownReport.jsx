import React from 'react';

function renderInline(text) {
  const parts = String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return <code key={idx} className="inline-code">{part.slice(1, -1)}</code>;
    }
    return part;
  });
}

export default function MarkdownReport({ content }) {
  if (!content) return null;
  const lines = content.split(/\r?\n/);
  const blocks = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i].trim();
    if (!line) {
      i += 1;
      continue;
    }
    if (line.startsWith('|') && i + 1 < lines.length && lines[i + 1].trim().startsWith('|')) {
      const tableLines = [];
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        tableLines.push(lines[i].trim());
        i += 1;
      }
      const parseRow = (row) =>
        row
          .replace(/^\|/, '')
          .replace(/\|$/, '')
          .split('|')
          .map((c) => c.trim());
      const headers = parseRow(tableLines[0]);
      const dataRows = tableLines.slice(2).map(parseRow);
      blocks.push(
        <div className="report-table-wrap" key={`tbl-${i}`}>
          <table>
            <thead>
              <tr>{headers.map((h, idx) => <th key={idx}>{renderInline(h)}</th>)}</tr>
            </thead>
            <tbody>
              {dataRows.map((r, rIdx) => (
                <tr key={rIdx}>
                  {headers.map((_, cIdx) => <td key={cIdx}>{renderInline(r[cIdx] || '')}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    if (line.startsWith('### ')) {
      blocks.push(<h4 key={i} className="report-h4">{renderInline(line.slice(4))}</h4>);
      i += 1;
    } else if (line.startsWith('## ')) {
      blocks.push(<h3 key={i} className="report-h3">{renderInline(line.slice(3))}</h3>);
      i += 1;
    } else if (line.startsWith('# ')) {
      blocks.push(<h2 key={i} className="report-h2">{renderInline(line.slice(2))}</h2>);
      i += 1;
    } else if (/^[-*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^[-*]\s+/, ''));
        i += 1;
      }
      blocks.push(
        <ul key={`ul-${i}`} className="report-list">
          {items.map((it, idx) => <li key={idx}>{renderInline(it)}</li>)}
        </ul>
      );
    } else if (/^\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ''));
        i += 1;
      }
      blocks.push(
        <ol key={`ol-${i}`} className="report-list ordered">
          {items.map((it, idx) => <li key={idx}>{renderInline(it)}</li>)}
        </ol>
      );
    } else if (/^---+$/.test(line)) {
      blocks.push(<hr key={i} className="report-hr" />);
      i += 1;
    } else {
      blocks.push(<p key={i} className="report-p">{renderInline(line)}</p>);
      i += 1;
    }
  }

  return <div className="report-body">{blocks}</div>;
}
