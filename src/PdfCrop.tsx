import { useEffect, useRef, useState, type PointerEvent, type RefObject } from 'react'
import { rectangleText, type Passage } from './selection'

type Point = { x: number; y: number }
type Rect = Point & { width: number; height: number }
type Props = {
  frame: RefObject<HTMLDivElement | null>
  // A TeX source has no page number or bitmap. Keep its selected characters as text.
  page?: number
  finish: (pass: Passage) => void
  hint: (message: string) => void
}

// Keep the drag anchored to the PDF, even when the viewport scrolls.
function point(e: PointerEvent<HTMLDivElement>) {
  const bounds = e.currentTarget.getBoundingClientRect()
  const unit = (n: number) => Math.min(1, Math.max(0, n))
  return {
    x: unit((e.clientX - bounds.left) / bounds.width),
    y: unit((e.clientY - bounds.top) / bounds.height),
  }
}

function rectangle(a: Point, b: Point): Rect {
  return {
    x: Math.min(a.x, b.x),
    y: Math.min(a.y, b.y),
    width: Math.abs(a.x - b.x),
    height: Math.abs(a.y - b.y),
  }
}

// Read only the selected pixels from PDF.js's full-resolution canvas. The
// visible text layer, clickable marks, browser chrome and margins stay local.
function croppedPng(source: HTMLCanvasElement, rect: Rect) {
  const x = Math.ceil(source.width * rect.x)
  const y = Math.ceil(source.height * rect.y)
  const w = Math.floor(source.width * (rect.x + rect.width)) - x
  const h = Math.floor(source.height * (rect.y + rect.height)) - y
  const out = document.createElement('canvas')
  const context = out.getContext('2d')
  if (!context || w < 1 || h < 1) return
  const maxBytes = 4 * 1024 * 1024
  let scale = Math.min(1, 3000 / Math.max(w, h), Math.sqrt(5_000_000 / (w * h)))
  // Text PDFs normally fit on the first pass; dense scanned pages may not.
  for (let attempt = 0; attempt < 5; attempt++) {
    out.width = Math.max(1, Math.floor(w * scale))
    out.height = Math.max(1, Math.floor(h * scale))
    context.imageSmoothingQuality = 'high'
    context.drawImage(source, x, y, w, h, 0, 0, out.width, out.height)
    const data = out.toDataURL('image/png')
    if (data.startsWith('data:image/png;base64,') && data.length * 0.75 <= maxBytes) return data
    scale *= 0.72
  }
}

export function PdfCrop({ frame, page, finish, hint }: Props) {
  const surface = useRef<HTMLDivElement>(null)
  // Suppress touch compatibility clicks and kinetic scroll. Otherwise a fast
  // drag can consume the next tap on the preview's image/text switch.
  useEffect(() => {
    const target = surface.current!
    const prevent = (e: TouchEvent) => e.preventDefault()
    target.addEventListener('touchstart', prevent, { passive: false })
    return () => target.removeEventListener('touchstart', prevent)
  }, [])
  const start = useRef<(Point & { id: number }) | null>(null)
  const [region, setRegion] = useState<Rect>()
  function reset() {
    start.current = null
    setRegion(undefined)
  }
  function end(e: PointerEvent<HTMLDivElement>) {
    const anchor = start.current
    if (!anchor || anchor.id !== e.pointerId) return
    const rect = rectangle(anchor, point(e))
    reset()
    const root = frame.current
    const canvas = root?.querySelector('canvas')
    if (!root) return
    const bounds = (canvas || root).getBoundingClientRect()
    const area = new DOMRect(
      bounds.left + bounds.width * rect.x,
      bounds.top + bounds.height * rect.y,
      bounds.width * rect.width,
      bounds.height * rect.height,
    )
    if (area.width < 8 || area.height < 6) {
      hint('选区太小，请拖动框选一段公式或文字。')
      return
    }
    if (page === undefined) {
      const selection = rectangleText(root, area)
      if (!selection) {
        hint('框内未找到文字，请重新框选源码。')
        return
      }
      finish({ selection, pdf: false, before: '', after: '' })
      return
    }
    if (!canvas) return
    try {
      const image = croppedPng(canvas, rect)
      if (image) {
        finish({
          selection: rectangleText(root, area),
          crop: { image, asText: false },
          before: '',
          after: '',
          pdf: true,
          page,
        })
        return
      }
    } catch {
      // Canvas readback may be restricted by browser privacy settings.
    }
    hint('截取失败，请缩小选区或退出框选后划选文字。')
  }
  return (
    <div
      ref={surface}
      className="pdf-crop-overlay"
      onClick={(e) => e.stopPropagation()}
      onContextMenu={(e) => e.preventDefault()}
      onPointerDown={(e) => {
        if (!e.isPrimary || e.button !== 0 || start.current) return
        if (e.pointerType === 'mouse') e.preventDefault()
        e.currentTarget.setPointerCapture(e.pointerId)
        start.current = { ...point(e), id: e.pointerId }
        hint('')
      }}
      onPointerMove={(e) => {
        if (start.current?.id === e.pointerId) setRegion(rectangle(start.current, point(e)))
      }}
      onLostPointerCapture={(e) => {
        if (start.current?.id === e.pointerId) reset()
      }}
      onPointerCancel={reset}
      onPointerUp={end}
    >
      {region && (
        <div
          className="pdf-crop-box"
          style={{
            left: region.x * 100 + '%',
            top: region.y * 100 + '%',
            width: region.width * 100 + '%',
            height: region.height * 100 + '%',
          }}
        />
      )}
    </div>
  )
}
