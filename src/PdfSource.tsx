import { useEffect, useRef, useState } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  ZoomIn,
  ZoomOut,
  Maximize,
  ScanLine,
  Scan,
  X,
} from 'lucide-react'
import type { PDFDocumentProxy, PDFPageProxy } from 'pdfjs-dist'
import type { Choose, Paper, Result } from './types'
import { PdfCrop } from './PdfCrop'
import type { Passage } from './selection'
import { Modal } from './Dialogs'
import './pdf.css'
import worker from 'pdfjs-dist/legacy/build/pdf.worker.min.mjs?url'

// The file is a local blob URL. Never follow URLs or execute actions embedded
// in a PDF. Only named *internal* lemma and equation targets can be clicked.
type Props = {
  pdf: string
  paper: Paper
  node: Result
  proof: boolean
  equation?: string
  choose: Choose
  onCrop: (pass: Passage) => void
  onPage?: (page: number) => void
  initialOffset?: number
  remember?: (offset: number) => void
}
type Line = { x: number; y: number; top: number; text: string }
type Box = { x: number; y: number; w: number; h: number }
type Hotspot = Box & { name: string }
type Content = Awaited<ReturnType<PDFPageProxy['getTextContent']>>
type Dest = { page: number; y: number }
export type DocumentState = {
  doc: PDFDocumentProxy
  targets: Map<string, Dest>
  TextLayer: typeof import('pdfjs-dist').TextLayer
}
const proofHeading =
  /^(?:\d+(?:\.\d+)*\.?\s*)?(?:proofs?\s+of\b|proof[.：:\s]|证明|(?:定理|命题|引理)[\d.\s]+的证明)/i
const boundary =
  /^(?:(?:theorem|proposition|corollary|claim|lemma|fact|remark|example|definition|定理|引理|命题|推论|注|例|定义)\s*[\d.:：]|acknowledg(?:e)?ments?|references\b|参考文献|致谢)/i
const numberName =
  /^(equation|theorem|thm|lemma|lem|claim|proposition|prop|corollary|cor)\.([A-Z]?\d+(?:\.\d+)*[a-z]?)$/i
const kinds: Record<string, string> = {
  定理: '(?:main\\s*)?(?:theorem|thm\\.?|定理)',
  引理: '(?:lemma|lem\\.?|引理)',
  命题: '(?:proposition|prop\\.?|命题)',
  推论: '(?:corollary|cor\\.?|推论)',
  断言: '(?:claim|fact|断言)',
}

async function openDocument(pdf: string) {
  const [lib, bytes] = await Promise.all([
    import('pdfjs-dist/legacy/build/pdf.mjs'),
    fetch(pdf).then((r) => r.arrayBuffer()),
  ])
  lib.GlobalWorkerOptions.workerSrc = worker
  const loading = lib.getDocument({
    data: bytes,
    // Embedded CJK fonts without ToUnicode depend on local Adobe CMaps.
    cMapUrl: import.meta.env.DEV ? '/node_modules/pdfjs-dist/cmaps/' : '/cmaps/',
    useWasm: false,
    disableWorkerRendering: true,
    useSystemFonts: true,
    maxImageSize: 16_000_000,
  })
  const doc = await loading.promise.catch(async (err) => {
    await loading.destroy()
    throw err
  })
  const targets = new Map<string, Dest>()
  try {
    const dests = await doc.getDestinations()
    const pages = new Map<string, number>()
    for (const [name, dest] of dests) {
      if (!numberName.test(name) || !dest || dest[1]?.name !== 'XYZ' || typeof dest[3] !== 'number')
        continue
      const ref = dest[0]
      const key = ref?.num + '.' + ref?.gen
      if (!pages.has(key)) pages.set(key, 1 + (await doc.getPageIndex(ref)))
      targets.set(name, { page: pages.get(key)!, y: dest[3] })
      if (targets.size >= 6000) break
    }
  } catch {
    /* Files without a usable name tree can still be rendered. */
  }
  return { doc, targets, TextLayer: lib.TextLayer }
}

// Keep one worker alive during a short navigation between nodes. A closed
// reader releases the document, even if it is still being loaded.
const documents = new Map<string, { promise: Promise<DocumentState>; users: number }>()
export function acquirePdf(pdf: string) {
  const entry = documents.get(pdf) || { promise: openDocument(pdf), users: 0 }
  documents.set(pdf, entry)
  entry.users++
  return {
    promise: entry.promise,
    release: () => {
      entry.users--
      setTimeout(() => {
        if (entry.users !== 0 || documents.get(pdf) !== entry) return
        documents.delete(pdf)
        entry.promise.then((s) => s.doc.loadingTask.destroy()).catch(() => {})
      }, 500)
    },
  }
}

async function pageGeometry(
  page: PDFPageProxy,
  content: Content | undefined,
  node: Result,
  proof: boolean,
  first: number,
  last: number,
  full: boolean,
) {
  const viewport = page.getViewport({ scale: 1 })
  const width = viewport.width,
    height = viewport.height
  const whole = { x: 0, y: 0, w: width, h: height }
  const hotspots: Hotspot[] = []
  const annotations = await page.getAnnotations().catch(() => [])
  for (const a of annotations) {
    if (typeof a.dest !== 'string' || !numberName.test(a.dest) || !a.rect) continue
    const [x1, y1] = viewport.convertToViewportPoint(a.rect[0], a.rect[1])
    const [x2, y2] = viewport.convertToViewportPoint(a.rect[2], a.rect[3])
    hotspots.push({
      name: a.dest,
      x: Math.min(x1, x2),
      y: Math.min(y1, y2),
      w: Math.abs(x2 - x1),
      h: Math.abs(y2 - y1),
    })
  }
  const labels: Hotspot[] = []
  if (!content || page.rotate !== 0) return { box: whole, hotspots, labels }
  const { items } = content
  const lines: Line[] = []
  let minX = width,
    maxX = 0
  for (const item of items) {
    if (!('str' in item) || !item.str.trim()) continue
    const [x, y] = viewport.convertToViewportPoint(item.transform[4], item.transform[5])
    if (y < height * 0.035 || y > height * 0.965) continue
    const label = item.str.trim().match(/^[（(]\s*([A-Z]?\d+(?:\.\d+)*[a-z]?)\s*[)）]$/)
    if (label && x > width * 0.65) {
      const h = Math.abs(item.height)
      labels.push({ name: label[1], x, y: y - h, w: item.width, h })
    }
    const lastLine = lines.at(-1)
    if (lastLine && Math.abs(lastLine.y - y) < 2) lastLine.text += ' ' + item.str.trim()
    else lines.push({ x, y, top: y - Math.abs(item.height), text: item.str.trim() })
    minX = Math.min(minX, x)
    maxX = Math.max(maxX, x + item.width)
  }
  if (full || !lines.length || node.sectionType || node.locatedBy || node.proofSections)
    return { box: whole, hotspots, labels }
  lines.sort((a, b) => a.y - b.y)
  const [kind, num] = node.label.split(/\s+/)
  const anchor =
    num && kinds[kind]
      ? new RegExp(
          '^' + kinds[kind] + '\\s*' + num.replace(/[^a-z0-9]/gi, '\\$&') + '(?!\\d|\\.\\d)',
          'i',
        )
      : null
  let start = 0,
    end = height
  if (page.pageNumber === first) {
    const heading = lines.find((l) => anchor?.test(l.text))
    let begin = heading
    if (proof) {
      const candidates = lines.filter((l) => proofHeading.test(l.text))
      begin =
        candidates.find((l) => l.text.includes(num) && /proofs?\s+of|的证明/i.test(l.text)) ||
        candidates.find((l) => l.y > (heading?.y || 0))
    }
    if (!begin) return { box: whole, hotspots, labels }
    start = Math.max(0, begin.top - 3)
  } else {
    const body = lines.find((l) => l.y > height * 0.085)
    start = Math.max(0, (body?.top || 0) - 8)
  }
  if (page.pageNumber === last) {
    const after = lines.find(
      (l) => l.top > start + 10 && (boundary.test(l.text) || (!proof && proofHeading.test(l.text))),
    )
    end = after ? after.top - 2 : Math.min(height, lines.at(-1)!.y + 9)
  } else end = Math.min(height, lines.at(-1)!.y + 9)
  const x = Math.max(0, minX - 8),
    right = Math.min(width, maxX + 8)
  if (end - start < 16 || right - x < width * 0.55) return { box: whole, hotspots, labels }
  return { box: { x, y: start, w: right - x, h: end - start }, hotspots, labels }
}

// PDF.js lays text out in *uncropped*, unrotated PDF units. Apply one
// transform to the entire selectable surface, keeping every span and the
// browser's Range intact through zoom, horizontal scrolling and resizing.
async function selectableText(
  source: DocumentState,
  page: PDFPageProxy,
  content: Content,
  box: Box,
) {
  const viewport = page.getViewport({ scale: 1 })
  const items = content.items.filter((item) => {
    if (!('str' in item)) return false
    const [x, baseline] = viewport.convertToViewportPoint(item.transform[4], item.transform[5])
    // A previous line's descenders can just brush a clipped page edge.
    const y = page.rotate ? baseline : baseline - Math.abs(item.height) * 0.35
    return x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h
  })
  if (!items.some((item) => 'str' in item && item.str.trim())) return
  const layer = document.createElement('div')
  layer.className = 'pdf-text-layer'
  layer.dataset.page = String(page.pageNumber)
  const task = new source.TextLayer({
    container: layer,
    textContentSource: { ...content, items },
    viewport,
  })
  await task.render()
  const [left, bottom, right, top] = page.view
  const pageWidth = right - left
  const pageHeight = top - bottom
  layer.style.width = pageWidth + 'px'
  layer.style.height = pageHeight + 'px'
  const rotate =
    {
      90: 'rotate(90deg) translateY(-100%)',
      180: 'rotate(180deg) translate(-100%, -100%)',
      270: 'rotate(270deg) translateX(-100%)',
    }[viewport.rotation] || ''
  function fit(width: number, height: number) {
    layer.style.transform =
      'scale(' +
      width / box.w +
      ',' +
      height / box.h +
      ') translate(' +
      -box.x +
      'px,' +
      -box.y +
      'px) scale(' +
      page.userUnit +
      ') ' +
      rotate
  }
  return { layer, fit }
}

// Fallback for unlinked printed references. Measure the actual source
// characters rather than guessing their width from the length of the line.
// Only numbers with a unique destination are exposed by getTarget below.
function printedReferences(layer: HTMLElement, canvas: HTMLCanvasElement, links: Hotspot[]) {
  const page = canvas.getBoundingClientRect()
  if (!page.width || !page.height) return
  const range = document.createRange()
  for (const span of layer.querySelectorAll('span')) {
    const text = span.textContent || ''
    if (!span.firstChild || !/[（(]/.test(text)) continue
    for (const match of text.matchAll(/[（(]\s*([A-Z]?\d+(?:\.\d+)*[a-z]?)\s*[)）]/g)) {
      const start = match.index
      if (/[A-Za-z0-9]$/.test(text.slice(0, start))) continue
      range.setStart(span.firstChild, start)
      range.setEnd(span.firstChild, start + match[0].length)
      const r = range.getBoundingClientRect()
      const x = ((r.left - page.left) / page.width) * 100
      const y = ((r.top - page.top) / page.height) * 100
      const w = (r.width / page.width) * 100
      const h = (r.height / page.height) * 100
      if (!w || !h || (x > 65 && text.trim() === match[0])) continue
      if (links.some((a) => a.x < x + w && a.x + a.w > x && a.y < y + h && a.y + a.h > y)) continue
      links.push({ name: 'equation.' + match[1], x, y, w, h })
    }
  }
}

// A focusable button exposes each destination to the keyboard. Let the
// browser handle pointer selection even when a drag starts inside a link.
function linkAt(root: HTMLElement, x: number, y: number) {
  for (const button of root.querySelectorAll<HTMLButtonElement>('.pdf-hotspot')) {
    const r = button.getBoundingClientRect()
    if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return button
  }
}

export function PdfPage({
  source,
  current,
  first,
  last,
  full,
  zoom,
  props,
  standalone,
  crop,
}: {
  source: DocumentState
  current: number
  first: number
  last: number
  full: boolean
  zoom: number | string
  props: Props
  crop?: { finish: (pass: Passage) => void; hint: (message: string) => void }
  standalone?: (num: string) => void
}) {
  const { node, proof, choose, equation, paper } = props
  const host = useRef<HTMLDivElement>(null)
  const [links, showLinks] = useState<Hotspot[]>([])
  const [highlight, mark] = useState<number>()
  const [error, setError] = useState(false)
  const [ready, done] = useState(false)
  useEffect(() => {
    let stale = false
    let cancel = () => {}
    let observer: ResizeObserver | undefined
    done(false)
    setError(false)
    showLinks([])
    mark(undefined)
    async function draw() {
      const page = await source.doc.getPage(current)
      const content = await page.getTextContent().catch(() => undefined)
      const { box, hotspots, labels } = await pageGeometry(
        page,
        content,
        node,
        proof,
        first,
        last,
        full,
      )
      if (stale) return
      const scale = Math.min(3.25, 1850 / box.w, 3700 / box.h)
      const canvas = document.createElement('canvas')
      canvas.setAttribute('aria-label', 'PDF 原文第 ' + current + ' 页')
      canvas.width = Math.ceil(box.w * scale)
      canvas.height = Math.ceil(box.h * scale)
      const viewport = page.getViewport({ scale, offsetX: -box.x * scale, offsetY: -box.y * scale })
      const render = page.render({ canvas, viewport })
      cancel = () => render.cancel()
      const [, selection] = await Promise.all([
        render.promise,
        content && selectableText(source, page, content, box).catch(() => undefined),
      ])
      if (stale || !host.current) return
      const frame = host.current
      frame.replaceChildren(canvas)
      if (selection) {
        frame.append(selection.layer)
        const r = canvas.getBoundingClientRect()
        selection.fit(r.width, r.height)
        observer = new ResizeObserver(([entry]) => {
          const { width, height } = entry.contentRect
          selection.fit(width, height)
        })
        observer.observe(canvas)
      }
      const annotations = hotspots
        .filter((l) => l.y >= box.y - 2 && l.y + l.h <= box.y + box.h + 2)
        .map((l) => ({
          name: l.name,
          x: ((l.x - box.x) * 100) / box.w,
          y: ((l.y - box.y) * 100) / box.h,
          w: (l.w * 100) / box.w,
          h: (l.h * 100) / box.h,
        }))
      if (selection) printedReferences(selection.layer, canvas, annotations)
      showLinks(annotations)
      const dest = source.targets.get('equation.' + equation)
      const printed = labels.find((h) => h.name === equation)
      const y =
        dest?.page === current
          ? viewport.convertToViewportPoint(0, dest.y)[1] / canvas.height
          : printed
            ? (printed.y - box.y) / box.h
            : -1
      if (y >= 0 && y <= 1) mark(y * 100)
      done(true)
    }
    draw().catch(() => {
      if (!stale) setError(true)
    })
    return () => {
      stale = true
      observer?.disconnect()
      cancel()
    }
  }, [source, current, node.id, proof, first, last, full, equation])
  useEffect(() => {
    if (highlight !== undefined)
      host.current?.parentElement?.querySelector('.eq-focus')?.scrollIntoView({ block: 'center' })
  }, [highlight])
  function getTarget(name: string) {
    const parts = numberName.exec(name)!
    const num = parts[2]
    const eq = parts[1] === 'equation'
    const matches = paper.nodes.filter((n) =>
      eq
        ? n.statementEquations?.includes(num) || n.proofEquations?.includes(num)
        : n.label.split(/\s+/)[1] === num,
    )
    if (!matches.length && eq && standalone && source.targets.has(name))
      return { label: '原文公式 (' + num + ')', act: () => standalone(num) }
    if (matches.length !== 1) return
    const to = matches[0]
    return {
      id: to.id,
      label: to.label + (eq ? ' · 式 (' + num + ')' : ''),
      act: () =>
        choose(
          to.id,
          eq && to.proofEquations?.includes(num) ? 'proof' : 'statement',
          eq ? num : undefined,
        ),
    }
  }
  return (
    <div className="pdf-scroll">
      {error ? (
        <div className="pdf-msg">
          无法渲染第 {current} 页。
          <a className="text-button" href={props.pdf} target="_blank" rel="noreferrer">
            打开原始 PDF
          </a>
        </div>
      ) : !ready ? (
        <div className="pdf-msg">正在读取第 {current} 页…</div>
      ) : null}
      <div
        className="pdf-layer"
        style={{
          width: typeof zoom === 'number' ? zoom + '%' : zoom,
          visibility: ready ? 'visible' : 'hidden',
        }}
        onClick={(e) => {
          if (!crop && e.detail && window.getSelection()?.isCollapsed)
            linkAt(e.currentTarget, e.clientX, e.clientY)?.click()
        }}
        onMouseMove={(e) => {
          const root = e.currentTarget
          const hit = !crop && !e.buttons ? linkAt(root, e.clientX, e.clientY) : undefined
          const old = root.querySelector('.pdf-hotspot.hovered')
          if (old === hit) return
          old?.classList.remove('hovered')
          hit?.classList.add('hovered')
          root.title = hit?.title || ''
        }}
        onMouseLeave={(e) =>
          e.currentTarget.querySelector('.pdf-hotspot.hovered')?.classList.remove('hovered')
        }
      >
        <div ref={host} className="pdf-frame" />
        {crop && ready && <PdfCrop frame={host} page={current} {...crop} />}
        {highlight !== undefined && <div className="eq-focus" style={{ top: highlight + '%' }} />}
        {links.map((l, i) => {
          const to = getTarget(l.name)
          return to ? (
            <button
              className="pdf-hotspot"
              title={to.label}
              aria-label={'跳转到' + to.label}
              onClick={to.act}
              key={i}
              style={{ left: l.x + '%', top: l.y + '%', width: l.w + '%', height: l.h + '%' }}
            />
          ) : null
        })}
      </div>
    </div>
  )
}

export function PdfSource(props: Props) {
  const { pdf, node, proof, equation } = props
  const [state, set] = useState<DocumentState>()
  const [failed, fail] = useState(false)
  const [zoom, resize] = useState(100)
  const [full, toggle] = useState(false)
  const [cropping, arm] = useState(false)
  const [message, hint] = useState('')
  useEffect(() => {
    if (!cropping) return
    function cancel(e: KeyboardEvent) {
      if (e.key !== 'Escape' || e.isComposing || document.querySelector('dialog[open]')) return
      e.preventDefault()
      e.stopPropagation()
      arm(false)
    }
    window.addEventListener('keydown', cancel, true)
    return () => window.removeEventListener('keydown', cancel, true)
  }, [cropping])
  function finish(pass: Passage) {
    arm(false)
    props.onCrop(pass)
  }
  const [offset, setOffset] = useState(props.initialOffset || 0)
  function move(i: number) {
    setOffset(i)
    props.remember?.(i)
  }
  const [separate, inspect] = useState<string>()
  const separateDest = state?.targets.get('equation.' + separate)
  useEffect(() => {
    let closed = false
    const loading = acquirePdf(pdf)
    loading.promise
      .then((s) => {
        if (!closed) set(s)
      })
      .catch(() => {
        if (!closed) fail(true)
      })
    return () => {
      closed = true
      loading.release()
    }
  }, [pdf])
  const first = (proof ? node.proofPage : node.page) || 1
  const last = Math.max(first, (proof ? node.proofEndPage : node.statementEndPage) || first)
  const dest = state?.targets.get('equation.' + equation)
  const block =
    proof && equation
      ? node.proof.find((b) => b.type === 'equation' && b.number === equation)
      : undefined
  const destination = dest?.page ?? (block?.type === 'equation' ? block.page : undefined)
  const start = destination && destination >= first && destination <= last ? destination : first
  const current = Math.min(last, Math.max(first, start + offset))
  const stacked = !proof && !full && last === first + 1
  useEffect(() => {
    if (state) props.onPage?.(current)
  }, [state, current])
  if (failed) return <div className="pdf-msg">原页预览未加载，请打开上方的 PDF 原文。</div>
  if (!state) return <div className="pdf-msg">正在读取 PDF 原页…</div>
  return (
    <div className="pdf-view">
      <div className="pdf-toolbar">
        {!stacked && last > first && (
          <button title="上一页" disabled={current === first} onClick={() => move(offset - 1)}>
            <ChevronLeft size={16} />
          </button>
        )}
        <span>
          第 {stacked ? first + '–' + last : current} 页
          {!stacked && first !== last
            ? ' · ' + (current - first + 1) + ' / ' + (last - first + 1)
            : ''}
        </span>
        {!stacked && last > first && (
          <button title="下一页" disabled={current === last} onClick={() => move(offset + 1)}>
            <ChevronRight size={16} />
          </button>
        )}
        <div className="grow" />
        <button title="缩小原文" disabled={zoom <= 100} onClick={() => resize(zoom - 40)}>
          <ZoomOut size={15} />
        </button>
        <button title="放大原文" disabled={zoom >= 220} onClick={() => resize(zoom + 40)}>
          <ZoomIn size={15} />
        </button>
        <button title={full ? '定位段落' : '查看整页'} onClick={() => toggle(!full)}>
          {full ? <ScanLine size={15} /> : <Maximize size={14} />}
          {full ? '段落' : '整页'}
        </button>
        <button
          className="pdf-crop-toggle"
          aria-pressed={cropping}
          title={cropping ? '取消框选（Esc）' : '框选公式或文字，预览后问 AI'}
          onClick={() => {
            getSelection()?.removeAllRanges()
            hint('')
            arm(!cropping)
          }}
        >
          {cropping ? <X size={15} /> : <Scan size={15} />}
          {cropping ? '取消框选' : '框选问 AI'}
        </button>
        {cropping && (
          <div className="pdf-crop-hint" role="status">
            {message || '在本页拖动框选，松开后预览。'}
          </div>
        )}
      </div>
      {(stacked ? [first, last] : [current]).map((n) => (
        <PdfPage
          key={n}
          source={state}
          current={n}
          first={first}
          last={last}
          full={full}
          props={props}
          standalone={inspect}
          crop={cropping ? { finish, hint } : undefined}
          zoom={zoom}
        />
      ))}
      {separate && separateDest && (
        <Modal
          title={'式 (' + separate + ') · 第 ' + separateDest.page + ' 页'}
          close={() => inspect(undefined)}
        >
          <div className="pdf-separate">
            <PdfPage
              source={state}
              current={separateDest.page}
              first={separateDest.page}
              last={separateDest.page}
              full
              zoom={100}
              props={{
                ...props,
                equation: separate,
                choose: (...args) => {
                  inspect(undefined)
                  props.choose(...args)
                },
              }}
            />
          </div>
        </Modal>
      )}
    </div>
  )
}
