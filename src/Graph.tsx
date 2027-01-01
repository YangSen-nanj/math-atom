import { label as resultLabel } from './types'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import {
  AlignLeft,
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  ChevronRight,
  CircleCheck,
  CircleHelp,
  Focus,
  GitFork,
  List,
  Maximize,
  Minus,
  Plus,
  Search,
  Sparkles,
  LoaderCircle,
  Upload,
  X,
} from 'lucide-react'
import { type Choose, type Citation, type Paper, type Result, nodeTitle } from './types'
import { Badge, RefBadge } from './Badge'
import { Rich } from './Math'
import { layout, path } from './layout'

type Props = {
  paper: Paper
  reading?: string
  selected?: string
  choose: Choose
  visit: (ref: Citation) => void
  help: () => void
}
type Point = { x: number; y: number }
type Camera = { zoom?: number | 'fit'; center?: string; offset?: Point }

// Leave full statements to the reader. Avoid rendering half an equation or
// feeding a long, malformed PDF fragment to KaTeX on every card.
function preview(source: string) {
  const text = source
    .replace(/\$\$/g, '$')
    .replace(/[\u0000-\u001f]+/g, ' ')
    .trim()
  if (text.length <= 150) return text
  let short = text.slice(0, 148)
  if (short.split('$').length % 2 === 0) short = short.slice(0, short.lastIndexOf('$'))
  return short.trim() ? short.trim() + '…' : '查看完整结论'
}

export function Graph({ paper, selected, choose, visit, help, reading }: Props) {
  const view = useRef<HTMLDivElement>(null)
  const search = useRef<HTMLInputElement>(null)
  const drag = useRef<null | Point>(null)
  const pane = useRef<HTMLDivElement>(null)
  const [camera, setCamera] = useState<Camera>({})
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [query, setQuery] = useState('')
  const [finding, setFinding] = useState(false)
  const [mode, setMode] = useState<'graph' | 'list'>('graph')
  const [rootOnly, setRootOnly] = useState(false)
  const [pastMain, setPastMain] = useState(false)
  const narrow = size.w < 650
  const compact = size.h < 750
  const columns = narrow
    ? size.w < 425 && paper.nodes.length > 6
      ? 1
      : 2
    : Math.max(3, Math.floor(size.w / 244))
  const graph = useMemo(
    () => layout(paper, paper.mainId, narrow, compact, rootOnly, columns),
    [paper, narrow, compact, rootOnly, columns],
  )
  const nodes = useMemo(() => new Map(paper.nodes.map((n) => [n.id, n])), [paper])
  // A summary or a partial response alone does not complete a reading.
  // Fresh and restored explanations use the same two fields.
  const completed = useMemo(
    () =>
      new Set(
        paper.nodes
          .filter((n) => n.modelAnnotated && n.meaning?.trim() && n.role?.trim())
          .map((n) => n.id),
      ),
    [paper],
  )
  const refs = useMemo(() => new Map(paper.references.map((r) => [r.id, r])), [paper])
  const activeRefs = useMemo(() => {
    const used = new Set(paper.nodes.flatMap((n) => n.external))
    return paper.references.filter((r) => used.has(r.id))
  }, [paper])
  const segmented = !!paper.nodes[0]?.proofSections?.length
  const hasOther = graph.mainCount < paper.nodes.length
  const inset = hasOther && narrow ? 113 : 65
  const height = Math.max(1, size.h - inset - 65)
  const widthFit = Math.max(0.1, (size.w - (narrow ? 46 : 60)) / Math.max(graph.width, 1))
  const fit = Math.max(0.001, Math.min(1.1, widthFit, (height - 28) / Math.max(graph.height, 1)))
  // Long imports open at reading size, with the main theorem at the top.
  // Fit remains available for an overview, however tall the paper is.
  const automatic = Math.max(
    fit,
    Math.min(widthFit, graph.items.length > 6 || hasOther ? 0.89 : 0.52),
  )
  const scale = camera.zoom === 'fit' ? fit : (camera.zoom ?? automatic)
  const long = graph.height * scale > height - 27
  const wide = graph.width * scale > size.w - 16
  const divider = graph.sections[0]?.y
  const current = graph.items.find((item) => !item.ref && item.id === selected)
  const large = graph.items.length > 8
  const edges = useMemo(() => {
    const other: typeof graph.edges = []
    const active: typeof graph.edges = []
    const related = new Set<string>()
    for (const edge of graph.edges) {
      if (edge.from.key === selected || edge.to.key === selected) {
        active.push(edge)
        related.add(edge.from.key)
        related.add(edge.to.key)
      } else other.push(edge)
    }
    return { ordered: [...other, ...active], related }
  }, [graph, selected])

  function changeZoom(value: number, dx = 0, dy = 0) {
    if (!pane.current) return
    const zoom = Math.max(Math.min(0.05, fit), Math.min(2.2, value))
    const ratio = zoom / scale
    setCamera({
      zoom,
      offset: {
        x: (pane.current.scrollLeft + dx) * ratio - dx,
        y: (pane.current.scrollTop + dy) * ratio - dy,
      },
    })
  }

  useLayoutEffect(() => {
    const resize = new ResizeObserver(([entry]) => {
      setSize({ w: entry.contentRect.width, h: entry.contentRect.height })
    })
    resize.observe(view.current!)
    return () => resize.disconnect()
  }, [])
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (
        e.defaultPrevented ||
        (e.target as Element)?.closest?.('textarea,.ask-panel,[contenteditable]')
      )
        return
      if (e.key === 'Escape') {
        setFinding(false)
        setQuery('')
        search.current?.blur()
      }
      if (
        (e.key === '/' || ((e.metaKey || e.ctrlKey) && e.key === 'k')) &&
        !document.querySelector('dialog[open]') &&
        e.target !== search.current
      ) {
        e.preventDefault()
        search.current?.focus()
      }
    }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [])

  // The scroll surface has half a viewport of padding on every side. Its
  // scrollLeft/scrollTop thus equal the scene coordinates at the viewport center.
  const lastCamera = useRef<Camera | null>(null)
  useLayoutEffect(() => {
    const el = pane.current
    if (!el || !size.w) return
    const fresh = lastCamera.current !== camera
    lastCamera.current = camera
    const target =
      fresh && camera.center
        ? graph.items.find((item) => !item.ref && item.id === camera.center)
        : undefined
    // Preserve the entire row when it fits instead of panning neighboring
    // cards off the canvas just to center the selected card.
    const center = {
      x: (target && wide ? target.x + target.width / 2 : graph.width / 2) * scale,
      y:
        target && long
          ? (target.y + target.height / 2) * scale
          : Math.min((graph.height * scale) / 2, height / 2 - 14),
    }
    const offset = fresh && camera.offset ? camera.offset : center
    el.scrollTo(offset.x, offset.y)
  }, [size, height, mode, camera, rootOnly])

  // Navigation through the outline, equation links and browser-like reading
  // history must also reveal results outside the current branch.
  useLayoutEffect(() => {
    const el = pane.current
    if (!el || !selected || !size.w) return
    if (!current) {
      if (rootOnly) setRootOnly(false)
      return
    }
    const left = current.x * scale - el.scrollLeft + size.w / 2
    const top = current.y * scale - el.scrollTop + height / 2
    if (
      left < 0 ||
      left + current.width * scale > size.w ||
      top < 0 ||
      top + current.height * scale > height
    ) {
      el.scrollTo(
        (wide ? current.x + current.width / 2 : graph.width / 2) * scale,
        (long ? current.y + current.height / 2 : graph.height / 2) * scale,
      )
    }
  }, [selected, current?.x, current?.y, size, height, mode, rootOnly])

  useEffect(() => {
    const el = pane.current
    if (!el) return
    function wheel(e: WheelEvent) {
      if (!e.deltaY || (long && !e.ctrlKey && !e.metaKey)) return
      e.preventDefault()
      const box = pane.current!.getBoundingClientRect()
      changeZoom(
        scale * Math.exp(-Math.sign(e.deltaY) * 0.115),
        e.clientX - box.left - size.w / 2,
        e.clientY - box.top - height / 2,
      )
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => el.removeEventListener('wheel', wheel)
  }, [mode, scale, long, size, height, fit])

  function down(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0 || (e.pointerType === 'touch' && (long || wide))) return
    if ((e.target as Element).closest('button,.node') || e.target === e.currentTarget) return
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = {
      x: e.clientX + e.currentTarget.scrollLeft,
      y: e.clientY + e.currentTarget.scrollTop,
    }
    e.currentTarget.classList.add('panning')
  }
  function move(e: PointerEvent<HTMLDivElement>) {
    if (drag.current)
      e.currentTarget.scrollTo(drag.current.x - e.clientX, drag.current.y - e.clientY)
  }
  const term = query.trim().toLowerCase()
  const tag = query
    .trim()
    .match(/^(?:式|公式)?\s*[（(]?\s*([A-Za-z]?\d+(?:[.\-]\d+)*[a-z]?)\s*[)）]?$/)?.[1]
  const inProof = (n: Result) =>
    !!tag &&
    (n.proofEquations?.includes(tag) ||
      n.proof.some((b) => b.type === 'equation' && b.number === tag))
  const owns = (n: Result) => !!tag && (inProof(n) || n.statementEquations?.includes(tag))
  const owners = tag ? paper.nodes.filter(owns) : []
  const matches = owners.length
    ? owners
    : term
      ? paper.nodes.filter((n) =>
          [
            n.label,
            resultLabel(n, paper.mainId),
            n.title,
            n.summary,
            n.statement,
            ...(n.subsections || []),
          ]
            .join(' ')
            .toLowerCase()
            .includes(term),
        )
      : paper.nodes
  const matchedRefs = activeRefs.filter((r) =>
    [r.label, r.title, r.authors].join(' ').toLowerCase().includes(term),
  )
  function show(n: Result) {
    setMode('graph')
    setFinding(false)
    setQuery('')
    if (!graph.items.some((c) => !c.ref && c.id === n.id)) setRootOnly(false)
    setCamera({ center: n.id })
    if (tag && owns(n)) choose(n.id, inProof(n) ? 'proof' : 'statement', tag)
    else choose(n.id)
  }
  const ordered =
    mode === 'list' && paper.structure && !term
      ? [...matches].sort((a, b) => {
          const index = (n: Result) => (n.rank === 'main' ? 0 : n.rank === 'secondary' ? 1 : 2)
          return index(a) - index(b)
        })
      : matches
  const entries = (
    <>
      {ordered.map((n) => (
        <button
          className={
            'row-entry' +
            (n.id === selected ? ' current' : '') +
            (completed.has(n.id) ? ' completed' : '')
          }
          key={n.id}
          onClick={() => show(n)}
        >
          <Badge node={n} main={paper.mainId} />
          <span className="ellipsis">
            <Rich text={preview(n.title !== n.label ? n.title : n.summary)} />
          </span>
          {completed.has(n.id) && (
            <CircleCheck className="completion-mark" size={16} aria-label="已解读" />
          )}
          <ChevronRight size={15} />
        </button>
      ))}
      {matchedRefs.map((r) => (
        <button
          className="row-entry"
          key={'ref:' + r.id}
          onClick={() => {
            setQuery('')
            setFinding(false)
            visit(r)
          }}
        >
          <RefBadge />
          <span className="ellipsis">
            {r.label} {r.title}
          </span>
          <ArrowUpRight size={15} />
        </button>
      ))}
      {!matches.length && !matchedRefs.length && <div className="empty">没有匹配的结果</div>}
    </>
  )
  return (
    <main ref={view} className={'workspace ' + mode + (narrow ? ' narrow' : '')}>
      <div className="workspace-tools">
        <div className="views floating">
          <button
            aria-pressed={mode === 'graph'}
            onClick={() => {
              setQuery('')
              setMode('graph')
            }}
          >
            <GitFork className="flip" size={16} />
            依赖图
          </button>
          <button
            aria-pressed={mode === 'list'}
            onClick={() => {
              setFinding(false)
              setMode('list')
            }}
          >
            <List size={17} />
            大纲
          </button>
        </div>
        {mode === 'graph' && !hasOther && large && !narrow && (
          <div className="graph-count">
            {paper.nodes.length} 个结论 · {graph.edges.length} 条依赖
          </div>
        )}
        {mode === 'graph' && hasOther && (
          <div className="views scope floating" role="group" aria-label="显示范围">
            <button
              aria-pressed={!rootOnly}
              title="显示全文的所有结论"
              onClick={() => {
                setRootOnly(false)
                setCamera({})
              }}
            >
              全文 <span>{paper.nodes.length}</span>
            </button>
            <button
              aria-pressed={rootOnly}
              title="仅显示主定理及其前提"
              onClick={() => {
                setRootOnly(true)
                setCamera({})
                if (selected && selected !== paper.mainId) choose(paper.mainId, 'statement', undefined, true)
              }}
            >
              主定理依赖 <span>{graph.mainCount}</span>
            </button>
          </div>
        )}
        <div
          className="search-wrap floating"
          onBlur={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget)) {
              setFinding(false)
              if (mode === 'graph') setQuery('')
            }
          }}
        >
          <Search size={16} />
          <input
            ref={search}
            placeholder="搜索节点或公式编号"
            aria-label="搜索节点"
            value={query}
            onFocus={() => setFinding(true)}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && matches[0]) {
                show(matches[0])
                search.current?.blur()
              }
            }}
          />
          {query ? (
            <button className="bare" title="清空搜索" onClick={() => setQuery('')}>
              <X size={14} />
            </button>
          ) : (
            <kbd>/</kbd>
          )}
          {finding && mode === 'graph' && <div className="search-menu popover">{entries}</div>}
        </div>
      </div>
      {mode === 'list' ? (
        <div className="outline">
          <h2>
            <AlignLeft size={20} />
            论文大纲
          </h2>
          <p>
            {paper.authors} {paper.year} {paper.authors || paper.year ? '· ' : ''}
            {paper.nodes.length} 个{segmented ? '节点' : '结论'} · {activeRefs.length} 篇外部文献
            {completed.size > 0 && ' · 已解读 ' + completed.size + ' 个节点'}
          </p>
          {paper.structure && (
            <p className="ranking-note">
              {paper.structure.source === 'model' ? '模型分析' : '本地识别'} ·{' '}
              {paper.structure.mainIds.length} 条主结论
              {paper.structure.secondaryIds.length
                ? ' · ' + paper.structure.secondaryIds.length + ' 条副定理或次要结论'
                : ''}
            </p>
          )}
          <div className="outline-list">{entries}</div>
        </div>
      ) : (
        <>
          <div
            ref={pane}
            className={'graph-pane' + (long ? ' long' : '') + (wide ? ' wide' : '')}
            style={{ top: inset }}
            onScroll={(e) => {
              const top = e.currentTarget.scrollTop - height / 2
              setPastMain(
                divider != null
                  ? top + 30 >= divider * scale
                  : top + height >= graph.height * scale - 2,
              )
            }}
            onPointerDown={down}
            onPointerMove={move}
            onLostPointerCapture={(e) => {
              drag.current = null
              e.currentTarget.classList.remove('panning')
            }}
          >
            <div
              className="graph-space"
              style={{ width: graph.width * scale + size.w, height: graph.height * scale + height }}
            >
              <div
                className="scene"
                style={{
                  transform:
                    'translate(' + size.w / 2 + 'px,' + height / 2 + 'px) scale(' + scale + ')',
                  visibility: size.w ? 'visible' : 'hidden',
                }}
              >
                {graph.sections.map((section) => (
                  <div
                    key={section.title}
                    className="graph-section"
                    style={{ top: section.y, width: graph.width }}
                  >
                    {section.title}
                    <span>{section.count}</span>
                  </div>
                ))}
                <svg
                  className={'wires' + (large && selected ? ' dense' : '')}
                  width={graph.width}
                  height={graph.height}
                  aria-hidden
                >
                  <defs>
                    {['normal', 'accent', 'linked', 'external', 'branch'].map((k) => (
                      <marker
                        key={k}
                        id={k}
                        viewBox="0 0 10 10"
                        refX="8"
                        refY="5"
                        markerWidth="6.5"
                        markerHeight="6.5"
                        orient="auto-start-reverse"
                      >
                        <path d="M1 1 L8 5 L1 9" className={'arrow ' + k} />
                      </marker>
                    ))}
                  </defs>
                  {edges.ordered.map((edge) => {
                    const { from, to } = edge
                    const color = nodes.get(from.id)?.proofRoots?.includes(to.id)
                      ? 'branch'
                      : to.ref
                        ? typeof paper.links?.[to.id] === 'string'
                          ? 'linked'
                          : 'external'
                        : selected === from.id || selected === to.id
                          ? 'accent'
                          : 'normal'
                    return (
                      <path
                        key={from.key + '→' + to.key}
                        d={path(edge, graph)}
                        className={'wire ' + color}
                        markerEnd={'url(#' + color + ')'}
                      />
                    )
                  })}
                </svg>
                {graph.items.map((item) => {
                  const { x, y, width, height, key, id } = item
                  const style = { left: x, top: y, width, height }
                  if (item.ref) {
                    const r = refs.get(id)
                    if (!r) return null
                    const linked = typeof paper.links?.[id] === 'string'
                    return (
                      <button
                        key={key}
                        className={'node citation ' + (linked ? 'linked' : '')}
                        style={style}
                        onClick={() => visit(r)}
                      >
                        <div className="node-top">
                          <RefBadge />
                          <span className="ref-open">
                            {linked ? <ArrowUpRight size={16} /> : <Upload size={15} />}
                          </span>
                        </div>
                        <h3>{r.label}</h3>
                        <div className="ref-name ellipsis">
                          {r.title || r.authors || '上传文献'}
                        </div>
                      </button>
                    )
                  }
                  const n = nodes.get(id)!
                  const isSelected = selected === id
                  const isComplete = completed.has(id)
                  const untitled = nodeTitle(n) === n.label
                  const summary =
                    n.proofSections && !n.modelFields?.includes('summary')
                      ? n.proofSections.length +
                        ' 个证明环节 · 第 ' +
                        n.proofPage +
                        '–' +
                        n.proofEndPage +
                        ' 页'
                      : preview(n.summary || n.statement)
                  return (
                    <div
                      key={key}
                      className={
                        'node ' +
                        (!!(paper.mapModel || paper.modelUsed) ? 'atom-card ' : '') +
                        (n.sectionType || n.proofSections ? 'chapter-node ' : '') +
                        (large && !isSelected && edges.related.has(key) ? 'related ' : '') +
                        (untitled ? 'untitled ' : '') +
                        (isComplete ? 'completed ' : '') +
                        (isSelected ? 'selected ' : '') +
                        (id === paper.mainId || n.rank === 'main' ? 'root-node' : '')
                      }
                      style={style}
                    >
                      <button
                        className="hit"
                        onClick={() => choose(id)}
                        title={!!(paper.mapModel || paper.modelUsed) ? n.summary : undefined}
                        aria-current={isSelected}
                        aria-label={untitled ? n.label : n.label + ' ' + n.title}
                        aria-description={isComplete ? '已解读' : undefined}
                      />
                      <div className="node-top">
                        <button
                          className="bare show-conditions"
                          title="查看依赖关系"
                          onClick={() => choose(id, 'conditions')}
                        >
                          <Badge node={n} main={paper.mainId} />
                          {reading === n.id ? (
                            <LoaderCircle
                              className="node-ai spin"
                              size={13}
                              aria-label="正在解读"
                            />
                          ) : isComplete ? (
                            <CircleCheck
                              className="node-ai completion-mark"
                              size={15}
                              aria-label="已解读"
                            />
                          ) : n.modelFields?.includes('summary') ? (
                            <Sparkles className="node-ai" size={13} aria-label="已生成结论摘要" />
                          ) : null}
                        </button>
                        {(untitled || n.sectionType) && n.page && <small>第 {n.page} 页</small>}
                        <button
                          className="method"
                          onClick={() => choose(id, 'proof')}
                          title={n.label + ' 的证明方法'}
                        >
                          {n.proofSections ? '路线' : n.sectionType ? '原文' : '方法'}
                          <ChevronRight size={14} />
                        </button>
                      </div>
                      {!untitled && (
                        <h3 className="ellipsis">
                          <Rich text={preview(nodeTitle(n))} />
                        </h3>
                      )}
                      <div
                        className={'summary ' + (!/^\$\$?[^$]+\$\$?$/.test(summary) ? 'long' : '')}
                      >
                        <Rich text={summary} />
                      </div>
                      {n.dependencies.length + n.external.length + (n.proofRoots?.length || 0) >
                        0 && <span className="port" />}
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
          <div className="workspace-foot">
            <div className="zoom floating">
              <button title="缩小" onClick={() => changeZoom(scale / 1.2)}>
                <Minus size={17} />
              </button>
              <button
                className="zoom-label"
                title="原始大小"
                onClick={() => {
                  changeZoom(1)
                }}
              >
                {scale < 0.01 ? '<1' : Math.round(scale * 100)}%
              </button>
              <button title="放大" onClick={() => changeZoom(scale * 1.2)}>
                <Plus size={17} />
              </button>
              <i />
              <button title="适应画布" onClick={() => setCamera({ zoom: 'fit' })}>
                <Maximize size={16} />
              </button>
              <button
                title="定位当前节点"
                onClick={() => setCamera({ zoom: 1, center: selected || paper.mainId })}
              >
                <Focus size={17} />
              </button>
              {long && (divider != null || large) && (
                <>
                  <i />
                  <button
                    className="jump-section"
                    title={pastMain ? '返回主定理' : divider != null ? '跳至其他结论' : '向下浏览'}
                    onClick={() => {
                      const el = pane.current!
                      const y = pastMain
                        ? 0
                        : divider != null
                          ? divider * scale
                          : Math.min(
                              el.scrollTop + height * 0.25,
                              graph.height * scale - height + 28,
                            )
                      el.scrollTo((graph.width * scale) / 2, y + height / 2 - 14)
                    }}
                  >
                    {pastMain ? <ArrowUp size={15} /> : <ArrowDown size={15} />}
                    <span>
                      {pastMain
                        ? '主定理'
                        : divider != null
                          ? segmented
                            ? '补充内容'
                            : '其他结论'
                          : '向下浏览'}
                    </span>
                  </button>
                </>
              )}
            </div>
            <div className="legend">
              <span>
                <i />
                文内依赖
              </span>
              {segmented && (
                <span>
                  <i className="branch" />
                  证明分支
                </span>
              )}
              {(!segmented || !!activeRefs.length) && (
                <span>
                  <i className="dash" />
                  外部引用
                </span>
              )}
              {activeRefs.some((r) => typeof paper.links?.[r.id] === 'string') && (
                <span>
                  <i className="linked" />
                  已关联
                </span>
              )}
              {completed.size > 0 && (
                <span className="read-legend" title={completed.size + ' 个节点已解读'}>
                  <CircleCheck size={14} aria-hidden />
                  已解读
                </span>
              )}
              <button title="阅读指南" className="bare" onClick={help}>
                <CircleHelp size={18} />
              </button>
            </div>
          </div>
        </>
      )}
    </main>
  )
}
