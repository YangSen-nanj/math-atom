import type { Paper, Result } from './types'

export type Passage = {
  selection: string
  before: string
  after: string
  page?: number
  number?: string
  pdf: boolean
  // Retain the preview locally when the user chooses text-only submission.
  crop?: { image: string; asText: boolean }
}

const element = (n: Node) => (n instanceof Element ? n : n.parentElement)

export function inReader(root: HTMLElement) {
  const sel = window.getSelection()
  if (!sel || sel.isCollapsed || !sel.rangeCount) return
  const range = sel.getRangeAt(0)
  if (!root.contains(range.commonAncestorContainer)) return
  if (
    element(range.commonAncestorContainer)?.closest(
      'summary,.select-hint,.pdf-toolbar,button:not(.inline-link)',
    )
  )
    return
  return range.cloneRange()
}

// KaTeX writes both a MathML tree and visual glyphs. Preserve each equation
// exactly once as TeX, even if a drag begins in the middle of a fraction.
function expandMath(range: Range) {
  const start = element(range.startContainer)?.closest('.katex')
  const end = element(range.endContainer)?.closest('.katex')
  if (start) range.setStartBefore(start)
  if (end) range.setEndAfter(end)
}

function plain(range: Range) {
  const fragment = range.cloneContents()
  for (const el of fragment.querySelectorAll(
    'script,style,canvas,summary,.makb-trace,details:not([open]),button:not(.inline-link),.pdf-toolbar,.select-hint,.equation-basis,.analyze,.qed,h3',
  ))
    el.remove()
  for (const math of fragment.querySelectorAll('.katex')) {
    const tex = math.querySelector('annotation[encoding="application/x-tex"]')?.textContent
    math.replaceWith(tex ? '$' + tex + '$' : math.querySelector('.katex-html')?.textContent || '')
  }
  for (const br of fragment.querySelectorAll('br')) br.replaceWith('\n')
  for (const el of fragment.querySelectorAll('div,p,li,pre,tr,section')) {
    el.before('\n')
    el.after('\n')
  }
  return clean(fragment.textContent || '')
    .replace(/[ \t]+\n/g, '\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

const clean = (s: string) =>
  s.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\uE000-\uF8FF\uFFFD]+/g, '〔缺字〕')
const shorten = (s: string, limit: number, tail = false) =>
  Array.from(clean(s))
    .slice(tail ? -limit : 0, tail ? undefined : limit)
    .join('')

// Keep the conclusion at the end of a long theorem as well as its assumptions.
function boundedExcerpt(text: string, limit: number) {
  const chars = Array.from(clean(text))
  if (chars.length <= limit) return chars.join('')
  const half = Math.floor((limit - 6) / 2)
  return chars.slice(0, half).join('') + '〔中间省略〕' + chars.slice(-half).join('')
}

export function passage(range: Range, pdf: boolean): Passage {
  const start = element(range.startContainer)
  const layer = start?.closest<HTMLElement>('.pdf-text-layer')
  const number = start?.closest<HTMLElement>('.equation')?.dataset.number
  const page = Number(layer?.dataset.page) || undefined
  expandMath(range)
  const neighbour = (before: boolean) => {
    const node = before ? range.startContainer : range.endContainer
    const region = element(node)?.closest('.pdf-text-layer, .original-code, .transcript, section')
    if (!region) return ''
    const span = new Range()
    span.selectNodeContents(region)
    if (before) span.setEnd(node, range.startOffset)
    else span.setStart(node, range.endOffset)
    return shorten(plain(span), 1200, before)
  }
  return {
    selection: plain(range),
    before: neighbour(true),
    after: neighbour(false),
    page,
    number,
    pdf,
  }
}

// A single PDF.js span may contain a whole line. At the edges, use actual
// character bounds so a narrow crop cannot copy the rest of that line.
export function rectangleText(frame: HTMLElement, area: DOMRect) {
  const range = new Range()
  let text = ''
  let checked = 0
  for (const item of frame.querySelectorAll('.pdf-text-layer :is(span, br), [data-source-line]')) {
    const source = item.hasAttribute('data-source-line')
    if (text.length >= 12000 || (checked >= 50000 && !source)) break
    if (item.tagName === 'BR') {
      if (text && !text.endsWith('\n')) text += '\n'
      continue
    }
    const node = item.firstChild
    if (!(node instanceof Text)) continue
    const r = item.getBoundingClientRect()
    if (
      !r.width ||
      !r.height ||
      r.left >= area.right ||
      r.top >= area.bottom ||
      r.right <= area.left ||
      r.bottom <= area.top
    )
      continue
    if (source && text && !text.endsWith('\n')) text += '\n'
    if (
      r.left >= area.left &&
      r.top >= area.top &&
      r.right <= area.right &&
      r.bottom <= area.bottom
    ) {
      text += node.data
      continue
    }
    let i = 0
    for (const letter of node.data) {
      if ((!source && ++checked > 50000) || text.length >= 12000) break
      range.setStart(node, i)
      i += letter.length
      range.setEnd(node, i)
      const glyph = range.getBoundingClientRect()
      const x = glyph.left + glyph.width / 2,
        y = glyph.top + glyph.height / 2
      if (x >= area.left && x < area.right && y >= area.top && y < area.bottom) text += letter
    }
  }
  return shorten(text.trim(), 12000)
}

// Send only numbered equations that can be located unambiguously in this
// paper. A label guessed from a page number is not sufficient.
export function askPayload(
  paper: Paper,
  node: Result,
  pass: Passage,
  question: string,
  numbers: string[],
) {
  const { number, crop, ...excerpt } = pass
  const known = new Set(numbers)
  const refs = new Set<string>()
  const add = (num?: string) => {
    if (num && known.has(num) && /^[\w][\w.\-:]{0,47}$/.test(num)) refs.add(num)
  }
  const scan = (s: string) => {
    for (const match of s.matchAll(
      /(?:[（(]([\w.\-:]+)[)）]|(?:公式|式|Equation|Eq\.?)\s*([A-Z]?\d+(?:\.\d+)*[a-z]?))/gi,
    ))
      add(match[1] || match[2])
  }
  scan(question)
  scan(pass.selection)
  if (!pass.pdf) add(number)
  for (const block of node.proof)
    if (block.type === 'equation' && number && block.number === number)
      for (const row of block.lines) row.refs?.forEach(add)
  scan(pass.before.slice(-500))
  scan(pass.after.slice(0, 500))
  const equations = new Map<string, string>()
  for (const owner of paper.nodes) {
    for (const num of owner.statementEquations || []) {
      if (!refs.has(num)) continue
      const match = owner.statement
        .match(/\$\$[\s\S]*?\$\$/g)
        ?.find((t) => t.includes('\\tag{' + num + '}'))
      if (match) equations.set(num, boundedExcerpt(match.slice(2, -2), 700))
      else if (pass.pdf && owner.statementEquations?.length === 1 && owner.statement.length <= 700)
        equations.set(num, clean(owner.statement))
    }
    for (const block of owner.proof) {
      if (block.type !== 'equation' || !block.number || !refs.has(block.number)) continue
      const formula = block.rawLayout || block.lines.map((l) => l.tex).join('\n')
      equations.set(block.number, boundedExcerpt(formula, 700))
    }
  }
  return {
    ...excerpt,
    ...(crop && !crop.asText ? { image: crop.image } : {}),
    question: question.trim(),
    title: paper.titleFromFile ? '' : shorten(paper.title, 300),
    label: shorten(node.label, 150),
    statement: boundedExcerpt(node.statement, 2000),
    equations: Object.fromEntries(
      [...refs]
        .filter((n) => equations.has(n))
        .slice(0, 8)
        .map((n) => [n, equations.get(n)]),
    ),
  }
}
