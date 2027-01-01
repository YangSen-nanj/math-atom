import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  FileText,
  Maximize,
  MoveHorizontal,
  Scan,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import { AskReader, type AskOptions } from './Ask'
import { PdfCrop } from './PdfCrop'
import { acquirePdf, PdfPage, type DocumentState } from './PdfSource'
import { sampleId, type Choose, type Paper, type Result, type Tab } from './types'
import type { Passage } from './selection'
import './original.css'

type Props = {
  paper: Paper
  file: File | undefined
  pdf?: string
  ask: AskOptions
  close: () => void
  choose: Choose
  initialPage?: number
  onPage?: (n: number) => void
}

// No currently selected theorem is guaranteed to describe an arbitrary page.
// Keep the question history paper-wide and let each passage carry its own page.
const original: Result = {
  id: 'original',
  kind: 'theorem',
  label: '论文原文',
  title: '',
  summary: '',
  meaning: '',
  role: '',
  statement: '',
  proof: [],
  assumptions: [],
  dependencies: [],
  external: [],
}

function referenceLinks(paper: Paper, navigate: Choose) {
  type Location = { id: string; tab: Tab }
  const locations = new Map<string, Location | null>()
  for (const node of paper.nodes) {
    function add(num: string, tab: Tab) {
      const prev = locations.get(num)
      if (prev === null || (prev && (prev.id !== node.id || prev.tab !== tab))) {
        locations.set(num, null)
      } else locations.set(num, { id: node.id, tab })
    }
    node.statementEquations?.forEach((num) => add(num, 'statement'))
    node.proofEquations?.forEach((num) => add(num, 'proof'))
    for (const block of node.proof)
      if (block.type === 'equation' && block.number) add(block.number, 'proof')
  }
  return {
    nodes: paper.nodes,
    numbers: [...locations.keys()].filter((num) => locations.get(num)),
    onNode: (id: string) => navigate(id, 'statement'),
    onRef: (num: string) => {
      const dest = locations.get(num)
      if (dest) navigate(dest.id, dest.tab, num)
    },
  }
}

// Use the parser's two supported encodings. Never execute source commands,
// resolve \input paths or treat the text of a paper as HTML.
async function texSource(file: File | undefined, demo: boolean) {
  let bytes: ArrayBuffer
  if (file) bytes = await file.arrayBuffer()
  else if (demo) {
    const res = await fetch('/api/example/source')
    if (!res.ok) throw new Error()
    bytes = await res.arrayBuffer()
  } else throw new Error()
  let raw: string
  try {
    raw = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    raw = new TextDecoder('gb18030', { fatal: true }).decode(bytes)
  }
  const text = raw.replace(/\r\n?/g, '\n')
  // Bound the live DOM for long papers. Preserve source line numbers across
  // blocks, even when an unusually long line needs multiple blocks.
  const blocks: { line: number; source: string }[] = []
  let line = 1,
    start = 0,
    first = 1
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '\n') line++
    if (line - first < 1500 && i - start < 160000) continue
    if (text.charCodeAt(i) >= 0xd800 && text.charCodeAt(i) <= 0xdbff) continue
    blocks.push({ line: first, source: text.slice(start, i + 1) })
    first = line
    start = i + 1
  }
  if (start < text.length || !blocks.length) blocks.push({ line: first, source: text.slice(start) })
  return blocks
}

type Source = { pdf: DocumentState } | { tex: Awaited<ReturnType<typeof texSource>> }

export function Original({ paper, file, pdf, ask, close, choose, initialPage = 1, onPage }: Props) {
  const body = useRef<HTMLDivElement>(null)
  const frame = useRef<HTMLDivElement>(null)
  const askCrop = useRef<((pass: Passage) => void) | null>(null)
  const [source, load] = useState<Source>()
  const [failed, fail] = useState(false)
  const [page, show] = useState(initialPage)
  const [typed, type] = useState<string>()
  const [zoom, setZoom] = useState(100)
  const [fit, setFit] = useState(false)
  const [cropping, arm] = useState(false)
  const [message, hint] = useState('')
  const doc = source && 'pdf' in source ? source.pdf : undefined
  const blocks = source && 'tex' in source ? source.tex : undefined
  const total = doc?.doc.numPages ?? blocks?.length ?? 0
  const clamp = (n: number) => Math.min(total || 1, Math.max(1, Math.round(n) || 1))
  const current = clamp(page)
  const block = blocks?.[current - 1]
  const lines = useMemo(() => block?.source.match(/[^\n]*\n|[^\n]+$/g) || [], [block])
  const navigate: Choose = (id, tab, equation) => choose(id, tab, equation, true)
  const links = referenceLinks(paper, navigate)

  useEffect(() => {
    let stale = false
    fail(false)
    load(undefined)
    const resource = pdf ? acquirePdf(pdf) : undefined
    const source: Promise<Source> = resource
      ? resource.promise.then((doc) => ({ pdf: doc }))
      : texSource(file, paper.id === sampleId).then((tex) => ({ tex }))
    source
      .then((s) => {
        if (!stale) load(s)
      })
      .catch(() => {
        if (!stale) fail(true)
      })
    return () => {
      stale = true
      resource?.release()
    }
  }, [pdf, file, paper.id])

  useLayoutEffect(() => {
    if (!source) return
    body.current?.scrollTo(0, 0)
    onPage?.(current)
  }, [source, current])

  function move(n: number) {
    type(undefined)
    if (n === current || !total) return
    getSelection()?.removeAllRanges()
    hint('')
    arm(false)
    show(clamp(n))
  }
  function commit() {
    if (typed && /^\d+$/.test(typed)) move(Number(typed))
    else type(undefined)
  }
  function finish(pass: Passage) {
    arm(false)
    askCrop.current?.(pass)
  }
  useEffect(() => {
    function keys(e: KeyboardEvent) {
      if (e.defaultPrevented || e.isComposing || document.querySelector('dialog[open]')) return
      if (cropping && e.key === 'Escape') {
        e.preventDefault()
        e.stopPropagation()
        arm(false)
        return
      }
      if (
        e.altKey ||
        e.metaKey ||
        e.ctrlKey ||
        e.shiftKey ||
        !total ||
        (e.target as Element)?.closest?.(
          'input, textarea, select, [contenteditable], .ask-panel',
        ) ||
        !getSelection()?.isCollapsed
      )
        return
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return
      e.preventDefault()
      move(clamp(current + (e.key === 'ArrowRight' ? 1 : -1)))
    }
    window.addEventListener('keydown', keys, true)
    return () => window.removeEventListener('keydown', keys, true)
  }, [cropping, current, total])

  function resize(next: number, whole = false) {
    // Keep the visible paragraph near the centre when adjusting magnification.
    const pane = body.current!
    const x = (pane.scrollLeft + pane.clientWidth / 2) / pane.scrollWidth
    const y = (pane.scrollTop + pane.clientHeight / 2) / pane.scrollHeight
    setFit(whole)
    setZoom(next)
    requestAnimationFrame(() => {
      if (pane !== body.current) return
      pane.scrollTo(
        whole ? 0 : x * pane.scrollWidth - pane.clientWidth / 2,
        whole ? 0 : y * pane.scrollHeight - pane.clientHeight / 2,
      )
    })
  }
  const unit = pdf ? '页' : '段'
  const step = pdf ? 25 : 10
  return (
    <div className="original-reader" aria-label="论文原文" role="region">
      <div className="original-toolbar">
        <button className="original-back" onClick={close} title="返回依赖图">
          <ArrowLeft size={17} /> 返回依赖图
        </button>
        <span className="original-filename ellipsis" title={file?.name || paper.title}>
          <FileText size={15} />
          <span className="ellipsis">{file?.name || paper.title}</span>
        </span>
        <div className="original-controls">
          {(pdf || total > 1) && (
            <>
              <button
                title={'上一' + unit}
                disabled={current <= 1}
                onClick={() => move(current - 1)}
              >
                <ChevronLeft size={17} />
              </button>
              <input
                className="original-page"
                aria-label={pdf ? '页码' : '源码段号'}
                inputMode="numeric"
                autoComplete="off"
                disabled={!total}
                maxLength={6}
                value={typed ?? String(current)}
                onFocus={(e) => e.target.select()}
                onChange={(e) => type(e.target.value)}
                onBlur={commit}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') e.currentTarget.blur()
                  if (e.key === 'Escape') {
                    e.preventDefault()
                    type(undefined)
                  }
                }}
              />
              <span aria-live="polite">
                / {total || '…'} {unit}
              </span>
              <button
                title={'下一' + unit}
                disabled={current >= total}
                onClick={() => move(current + 1)}
              >
                <ChevronRight size={17} />
              </button>
              <i />
            </>
          )}
          <button
            disabled={!total || fit || zoom <= 70}
            title="缩小原文"
            onClick={() => resize(zoom - step)}
          >
            <ZoomOut size={16} />
          </button>
          <button
            className="original-scale"
            disabled={!total}
            title="重置缩放"
            onClick={() => resize(100)}
          >
            {fit ? '整页' : zoom + '%'}
          </button>
          <button
            disabled={!total || zoom >= (pdf ? 300 : 200)}
            title="放大原文"
            onClick={() => resize(fit ? 100 : zoom + step)}
          >
            <ZoomIn size={16} />
          </button>
          {pdf && (
            <button
              disabled={!total}
              aria-pressed={fit}
              title={fit ? '适合宽度' : '适合整页'}
              onClick={() => resize(100, !fit)}
            >
              {fit ? <MoveHorizontal size={16} /> : <Maximize size={15} />}
            </button>
          )}
        </div>
        <span className="original-tip">{pdf ? '划选文字或框选公式' : '可划选或框选源码'}</span>
        <button
          disabled={!total}
          className="pdf-crop-toggle"
          aria-pressed={cropping}
          title={
            cropping
              ? '取消框选（Esc）'
              : pdf
                ? '框选公式或文字，预览后问 AI'
                : '框选 TeX 源码，以文字提问'
          }
          onClick={() => {
            getSelection()?.removeAllRanges()
            hint('')
            arm(!cropping)
          }}
        >
          {cropping ? <X size={16} /> : <Scan size={16} />}
          {cropping ? '取消框选' : '框选问 AI'}
        </button>
      </div>
      {cropping && (
        <div role="status" className="pdf-crop-hint">
          {message ||
            (pdf ? '拖动框选公式或文字，松开后预览图片。' : '拖动框选源码，松开后核对框内文字。')}
        </div>
      )}
      <div ref={body} className={'original-body' + (fit ? ' fit' : '')}>
        {failed ? (
          <div className="pdf-msg" role="alert">
            无法读取原文，请重新导入论文。
            {pdf && (
              <a href={pdf} target="_blank" rel="noreferrer">
                打开 PDF
              </a>
            )}
          </div>
        ) : !source ? (
          <div className="pdf-msg" role="status">
            正在读取原文…
          </div>
        ) : pdf && doc ? (
          <PdfPage
            key={current}
            source={doc}
            current={current}
            first={1}
            last={total}
            full
            zoom={fit ? 'fit-content' : 'min(' + zoom + '%, ' + 9 * zoom + 'px)'}
            props={{ paper, node: original, pdf, proof: false, choose: navigate, onCrop: finish }}
            crop={cropping ? { finish, hint } : undefined}
            standalone={(num) => {
              const target = doc.targets.get('equation.' + num)
              if (target) move(target.page)
            }}
          />
        ) : (
          block && (
            <div className="original-tex" ref={frame}>
              <pre className="original-code" style={{ fontSize: 0.145 * zoom + 'px' }}>
                {lines.map((line, index) => (
                  <span data-source-line={block.line + index} key={index}>
                    {line}
                  </span>
                ))}
              </pre>
              {cropping && <PdfCrop frame={frame} finish={finish} hint={hint} />}
            </div>
          )
        )}
      </div>
      <AskReader
        {...ask}
        body={body}
        paper={paper}
        node={original}
        askCrop={askCrop}
        links={links}
        pdf={!!pdf}
      />
    </div>
  )
}
