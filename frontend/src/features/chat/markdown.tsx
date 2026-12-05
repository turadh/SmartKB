import type { ReactNode } from 'react'

export function MarkdownView({ text }: { text: string }) {
  return <div className="markdown">{renderBlocks(text)}</div>
}

function renderBlocks(source: string): ReactNode[] {
  const lines = source.replaceAll('\r\n', '\n').split('\n')
  const blocks: ReactNode[] = []
  let index = 0
  let key = 0

  while (index < lines.length) {
    const line = lines[index]
    if (line.trim().startsWith('```')) {
      const code: string[] = []
      index += 1
      while (index < lines.length && !lines[index].trim().startsWith('```')) {
        code.push(lines[index])
        index += 1
      }
      index += 1
      blocks.push(<pre key={key}><code>{code.join('\n')}</code></pre>)
      key += 1
      continue
    }
    if (isTableStart(lines, index)) {
      const rows: string[][] = []
      rows.push(splitRow(lines[index]))
      index += 2
      while (index < lines.length && lines[index].includes('|')) {
        rows.push(splitRow(lines[index]))
        index += 1
      }
      blocks.push(
        <table key={key}>
          <tbody>
            {rows.map((row, rowIndex) => (
              <tr key={rowIndex}>
                {row.map((cell, cellIndex) =>
                  rowIndex === 0 ? <th key={cellIndex}>{inline(cell)}</th> : <td key={cellIndex}>{inline(cell)}</td>,
                )}
              </tr>
            ))}
          </tbody>
        </table>,
      )
      key += 1
      continue
    }
    if (/^#{1,3} /.test(line)) {
      const level = line.startsWith('###') ? 3 : line.startsWith('##') ? 2 : 1
      const content = line.replace(/^#{1,3} /, '')
      if (level === 1) {
        blocks.push(<h3 key={key}>{inline(content)}</h3>)
      } else if (level === 2) {
        blocks.push(<h4 key={key}>{inline(content)}</h4>)
      } else {
        blocks.push(<h5 key={key}>{inline(content)}</h5>)
      }
      key += 1
      index += 1
      continue
    }
    if (/^[-*] /.test(line)) {
      const items: string[] = []
      while (index < lines.length && /^[-*] /.test(lines[index])) {
        items.push(lines[index].slice(2))
        index += 1
      }
      blocks.push(<ul key={key}>{items.map((item, itemIndex) => <li key={itemIndex}>{inline(item)}</li>)}</ul>)
      key += 1
      continue
    }
    if (/^\d+\. /.test(line)) {
      const items: string[] = []
      while (index < lines.length && /^\d+\. /.test(lines[index])) {
        items.push(lines[index].replace(/^\d+\. /, ''))
        index += 1
      }
      blocks.push(<ol key={key}>{items.map((item, itemIndex) => <li key={itemIndex}>{inline(item)}</li>)}</ol>)
      key += 1
      continue
    }
    if (line.trim() === '') {
      index += 1
      continue
    }
    const paragraph: string[] = []
    while (index < lines.length && lines[index].trim() !== '' && !startsBlock(lines, index)) {
      paragraph.push(lines[index])
      index += 1
    }
    blocks.push(<p key={key}>{inline(paragraph.join('\n'))}</p>)
    key += 1
  }
  return blocks
}

function startsBlock(lines: string[], index: number): boolean {
  const line = lines[index]
  return line.trim().startsWith('```') || /^#{1,3} /.test(line) || /^[-*] /.test(line) || /^\d+\. /.test(line) || isTableStart(lines, index)
}

function isTableStart(lines: string[], index: number): boolean {
  const next = lines[index + 1]
  return Boolean(lines[index]?.includes('|') && next && /^\s*\|?\s*:?-{3,}/.test(next))
}

function splitRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim())
}

function inline(text: string): ReactNode[] {
  const nodes: ReactNode[] = []
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*)/g
  let last = 0
  let key = 0
  for (const match of text.matchAll(pattern)) {
    const token = match[0]
    const start = match.index ?? 0
    if (start > last) {
      nodes.push(text.slice(last, start))
    }
    if (token.startsWith('`')) {
      nodes.push(<code key={key}>{token.slice(1, -1)}</code>)
    } else {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>)
    }
    key += 1
    last = start + token.length
  }
  if (last < text.length) {
    nodes.push(text.slice(last))
  }
  return nodes
}
