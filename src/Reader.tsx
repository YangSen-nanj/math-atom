import { type ReactNode, useLayoutEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  Check,
  ChevronRight,
  Copy,
  FileText,
  Lightbulb,
  ListChecks,
  Sparkles,
  LoaderCircle,
  Maximize2,
  Minimize2,
  Route,
  Target,
  X,
} from 'lucide-react'
import { AskReader, type AskOptions } from './Ask'
import type { Passage } from './selection'
import { PdfSource } from './PdfSource'
import { Markdown } from './Markdown'
import { Badge, RefBadge } from './Badge'
import { Formula, Rich } from './Math'
import {
  type Result,
  type Paper,
  type Equation,
  type Tab,
  type Choose,
  type Citation,
  nodeTitle,
  sampleId,
} from './types'

type Links = {
  numbers: string[]
  onRef: (number: string) => void
  nodes: Result[]
  onNode: (id: string) => void
}
type Props = {
  ask: AskOptions
  node: Result
  paper: Paper
  tab: Tab
  number?: string
  index: number
  choose: Choose
  close: () => void
  back?: () => void
  visit: (ref: Citation) => void
  analyze: () => void
  cancel: () => void
  busy: boolean
  activeLabel?: string
  big: boolean
  expand: () => void
  pdf?: string
  missing: string[]
  supplement: () => void
}

function Display({ block, active }: { block: Equation; active: boolean }) {
  const rows = useRef<HTMLDivElement>(null)
  const viewport = useRef<HTMLDivElement>(null)
  const [sides, showSides] = useState(0)
  function measure() {
    const el = viewport.current
    if (!el) return
    const space = el.scrollWidth - el.clientWidth
    showSides(space <= 2 ? 0 : (el.scrollLeft > 1 ? 1 : 0) | (el.scrollLeft < space - 1 ? 2 : 0))
  }
  function shift(direction: number) {
    const el = viewport.current
    if (el) el.scrollBy({ left: direction * el.clientWidth * 0.8, behavior: 'smooth' })
  }
  useLayoutEffect(() => {
    const el = viewport.current,
      group = rows.current
    if (!el || !group) return
    el.scrollLeft = 0
    measure()
    const watcher = new ResizeObserver(measure)
    watcher.observe(el)
    watcher.observe(group)
    return () => watcher.disconnect()
  }, [block])
  useLayoutEffect(() => {
    // A relation at the start of a continuation row shares its column
    // with the first relation. Keep each source row as one selectable formula.
    const group = rows.current
    if (!group || block.lines.length < 2) return
    const first = group.querySelector('.math-row')
    const relation = first?.querySelector('.katex-html > .base > .mrel')
    if (!first || !relation) return
    const align = () => {
      const offset = Math.max(
        0,
        relation.getBoundingClientRect().left - first.getBoundingClientRect().left,
      )
      group.style.setProperty('--relation-indent', offset + 'px')
    }
    align()
    const observer = new ResizeObserver(align)
    observer.observe(first)
    return () => observer.disconnect()
  }, [block])
  return (
    <div className={'equation ' + (active ? 'highlight' : '')} data-number={block.number}>
      {block.rawLayout ? (
        <pre>{block.rawLayout}</pre>
      ) : (
        <div className="math-frame">
          <div className="math-lines" ref={viewport} onScroll={measure}>
            <div className="math-cluster" ref={rows}>
              {block.lines.map(({ tex }, i) => (
                <div
                  className={
                    i > 0 &&
                    /^(?:[=<>≤≥]|\\(?:le|ge|leq|geq|leqslant|geqslant|sim|approx|equiv|neq)\b)/.test(
                      tex.trim(),
                    )
                      ? 'math-row continuation'
                      : 'math-row'
                  }
                  key={i}
                >
                  <Formula tex={tex} display />
                </div>
              ))}
            </div>
          </div>
          {sides !== 0 && (
            <div className="formula-pan">
              <button onClick={() => shift(-1)} title="向左查看公式" disabled={!(sides & 1)}>
                <ArrowLeft size={14} />
              </button>
              <span aria-hidden="true" />
              <button onClick={() => shift(1)} title="向右查看公式" disabled={!(sides & 2)}>
                <ArrowRight size={14} />
              </button>
            </div>
          )}
        </div>
      )}
      {block.number && <span className="eq-number">({block.number})</span>}
    </div>
  )
}

function Transcript({
  label,
  initial = false,
  children,
}: {
  label: string
  initial?: boolean
  children: ReactNode
}) {
  // Render the text layer only on request. Large proof blocks can contain
  // hundreds of formula rows; the typeset page remains the default.
  const [loaded, load] = useState(initial)
  return (
    <details
      className="transcript"
      open={initial}
      onToggle={(e) => {
        if (e.currentTarget.open) load(true)
      }}
    >
      <summary>{label} · 公式以原页为准</summary>
      {loaded && children}
    </details>
  )
}

function EquationBasis({
  node,
  choose,
  locations,
}: Pick<Props, 'node' | 'choose'> & { locations: Map<string, { id: string; tab: Tab }> }) {
  const refs = new Map(
    (node.equationDependencies || []).map(({ number, target, source }) => [
      number,
      { id: target, tab: source as Tab },
    ]),
  )
  for (const block of node.proof) {
    if (block.type !== 'equation') continue
    for (const line of block.lines)
      for (const num of line.refs || []) {
        const owner = locations.get(num)
        if (owner && !refs.has(num)) refs.set(num, owner)
      }
  }
  if (!refs.size) return null
  return (
    <div className="equation-basis">
      <span>引用公式</span>
      {[...refs].map(([number, { id, tab }]) => (
        <button
          key={number}
          title={'查看公式 (' + number + ')'}
          onClick={() => choose(id, tab, number)}
        >
          ({number})
        </button>
      ))}
    </div>
  )
}

function RouteIndex({ paper, node, choose }: Pick<Props, 'paper' | 'node' | 'choose'>) {
  const sections = paper.nodes.filter((n) => node.proofSections?.includes(n.id))
  if (!sections.length) return null
  return (
    <section className="route-index">
      <h3>
        <Route size={17} />
        证明路线 <small>按原文顺序</small>
      </h3>
      {sections.map((n) => (
        <button key={n.id} className="row-entry" onClick={() => choose(n.id, 'proof')}>
          <Badge node={n} main={paper.mainId} />
          <span className="ellipsis">{n.title}</span>
          <small>第 {n.proofPage} 页</small>
          <ChevronRight size={15} />
        </button>
      ))}
    </section>
  )
}

function Conditions({
  paper,
  node,
  visit,
  choose,
  loc,
}: Pick<Props, 'paper' | 'node' | 'visit' | 'choose'> & {
  loc: Map<string, { id: string; tab: Tab }>
}) {
  const used = node.dependencies.map((id) => paper.nodes.find((n) => n.id === id)!)
  const external = node.external.map((id) => paper.references.find((r) => r.id === id)!)
  const consumers = paper.nodes.filter((n) => n.dependencies.includes(node.id))
  const row = (n: Result) => (
    <button className="row-entry" key={n.id} onClick={() => choose(n.id)}>
      <Badge node={n} main={paper.mainId} />
      <span className="ellipsis">
        <Rich text={nodeTitle(n) === n.label ? n.summary : nodeTitle(n)} />
      </span>
      <ChevronRight size={15} />
    </button>
  )
  return (
    <>
      {!!node.assumptions.length && (
        <section>
          <h3>假设条件</h3>
          {node.statementLayoutLoss ? (
            <button className="text-button" onClick={() => choose(node.id)}>
              在原页查看假设及公式 <ArrowRight size={15} />
            </button>
          ) : (
            <ul className="assumptions">
              {node.assumptions.map((a, i) => (
                <li key={i}>
                  <Rich text={a} />
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {!!used.length && (
        <section>
          <h3>文内前提</h3>
          {used.map(row)}
          <EquationBasis node={node} choose={choose} locations={loc} />
        </section>
      )}
      {!!external.length && (
        <section>
          <h3>外部结论</h3>
          {external.map((r) => (
            <button className="row-entry" key={r.id} onClick={() => visit(r)}>
              <RefBadge />
              <span className="ellipsis">
                {r.label} {r.title}
              </span>
              <ArrowUpRight size={16} />
            </button>
          ))}
        </section>
      )}
      {node.proofSections && <RouteIndex {...{ node, paper, choose }} />}
      {!node.proofSections && !used.length && !external.length && (
        <section>
          <h3>
            {node.sectionType
              ? '引用依据'
              : !node.proof.length
                ? '未找到单独证明'
                : node.assumptions.length
                  ? '仅依赖上述假设'
                  : '直接推导'}
          </h3>
          <p>未识别到需要调用的其他结论。</p>
          <button className="text-button" onClick={() => choose(node.id, 'proof')}>
            {node.proof.length ? '阅读证明' : '查看来源'} <ArrowRight size={15} />
          </button>
        </section>
      )}
      {!!consumers.length && (
        <section>
          <h3>使用这条结论的节点</h3>
          {consumers.map(row)}
        </section>
      )}
      {node.modelEvidence?.map((e, i) => (
        <section key={i}>
          <h3>模型判断依据 · {e.kind === 'method' ? '方法引用' : '前提引用'}</h3>
          <p>
            <Rich text={e.quote} />
          </p>
        </section>
      ))}
    </>
  )
}

export function Reader({
  node,
  paper,
  choose,
  tab,
  number,
  index,
  close,
  back,
  visit,
  big,
  expand,
  pdf,
  missing,
  supplement,
  analyze,
  ask,
  cancel,
  busy,
  activeLabel,
}: Props) {
  const [copied, setCopied] = useState(false)
  const body = useRef<HTMLDivElement>(null)
  const askCrop = useRef<((pass: Passage) => void) | null>(null)
  const onCrop = (pass: Passage) => askCrop.current?.(pass)
  const pageOffsets = useRef(new Map<string, number>())
  const positions = useRef(new Map<string, number>())
  const path = [node.id, tab, number].join('/')
  const loc = new Map<string, { id: string; tab: Tab }>()
  const ambiguous = new Set<string>()
  for (const n of paper.nodes) {
    function add(num: string, tab: Tab) {
      const prev = loc.get(num)
      if (prev && (prev.id !== n.id || prev.tab !== tab)) ambiguous.add(num)
      loc.set(num, { id: n.id, tab })
    }
    n.statementEquations?.forEach((num) => add(num, 'statement'))
    n.proofEquations?.forEach((num) => add(num, 'proof'))
    for (const b of n.proof) if (b.type === 'equation' && b.number) add(b.number, 'proof')
  }
  for (const num of ambiguous) loc.delete(num)
  const links: Links = {
    numbers: [...loc.keys()],
    nodes: paper.nodes,
    onRef: (num) => {
      const dest = loc.get(num)
      if (dest) choose(dest.id, dest.tab, num)
    },
    onNode: (id) => choose(id),
  }
  useLayoutEffect(() => {
    const container = body.current!
    if (number && !pdf) {
      if (tab === 'statement') {
        const source = Array.from(
          container.querySelectorAll<HTMLElement>('.statement .katex-display'),
        ).find((el) =>
          el.querySelector('annotation')?.textContent?.includes('\\tag{' + number + '}'),
        )
        if (source) {
          source.classList.add('highlight')
          source.dataset.number = number
          container.scrollTop +=
            source.getBoundingClientRect().top - container.getBoundingClientRect().top - 60
          return () => {
            source.classList.remove('highlight')
            delete source.dataset.number
          }
        }
      }
      const target = Array.from(container.querySelectorAll<HTMLElement>('.equation')).find(
        (e) => e.dataset.number === number,
      )
      if (target) {
        container.scrollTop = target.offsetTop - 28
        return
      }
    }
    container.scrollTop = positions.current.get(path) || 0
  }, [index, number, node.id, tab])
  const curated = paper.id === sampleId || !!paper.example
  const firstPage = (tab === 'proof' && node.proofPage) || node.page
  const viewPdf = !!pdf && !!firstPage
  const [visiblePage, setPage] = useState<{ path: string; page: number }>()
  const currentPage = visiblePage?.path === path ? visiblePage.page : firstPage
  const pdfPosition = {
    onPage: (page: number) => setPage({ path, page }),
    initialOffset: pageOffsets.current.get(path) || 0,
    remember: (offset: number) => pageOffsets.current.set(path, offset),
  }
  const aiNotes = paper.warnings?.filter(
    (w) => w.startsWith(node.label + ' ') && w !== node.detailError,
  )
  const explained = !!node.modelAnnotated
  const meaning = (curated || explained) && node.meaning?.trim()
  const role = (curated || explained) && node.role?.trim()
  const model = node.model || paper.modelUsed || paper.mapModel
  const generatedSummary = node.modelFields?.includes('summary')
  const transcript = (
    <div className="prose">
      {pdf ? (
        <Rich text={node.statement} {...links} />
      ) : (
        <Markdown text={node.statement} {...links} />
      )}
    </div>
  )
  const copy = async () => {
    const text =
      node.label +
      (node.title === node.label ? '' : ' ' + node.title) +
      '\n' +
      (tab === 'proof'
        ? node.proofSections
          ? node.proofSections.map((k) => paper.nodes.find((n) => n.id === k)?.title).join('\n')
          : node.proof
              .map((b) =>
                b.type === 'text' ? b.text : b.rawLayout || b.lines.map((l) => l.tex).join('\n'),
              )
              .join('\n')
        : node.statement)
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      const input = document.createElement('textarea')
      document.body.append(input)
      input.value = text
      input.select()
      const ok = document.execCommand('copy')
      input.remove()
      if (!ok) {
        window.prompt('复制以下内容', text)
        return
      }
    }
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  const primary = node.id === paper.mainId || node.rank === 'main'
  const detail = (
    <>
      {meaning && (
        <section className="understand">
          <h3>
            <Lightbulb size={18} />
            直观理解
          </h3>
          <Markdown text={meaning} {...links} />
        </section>
      )}
      {role && (!curated || !primary) && (
        <section className="role">
          <h3>
            <Target size={18} />
            {primary ? '在全文中的作用' : '对主定理的作用'}
          </h3>
          <Markdown text={role} {...links} />
        </section>
      )}
    </>
  )
  const inlineProof =
    tab === 'statement' && primary && (!!node.proof.length || !!node.proofSections)
  const proofBlocks =
    (tab === 'proof' || inlineProof) &&
    node.proof.map((block, i) =>
      block.type === 'text' ? (
        pdf ? (
          <p key={i}>
            <Rich text={block.text} {...links} />
          </p>
        ) : (
          <Markdown key={i} text={block.text} {...links} />
        )
      ) : (
        <Display key={i} block={block} active={!!number && number === block.number} />
      ),
    )
  const proofOffset = path + '/inline-proof'
  const proofPosition = inlineProof
    ? {
        initialOffset: pageOffsets.current.get(proofOffset) || 0,
        remember: (offset: number) => pageOffsets.current.set(proofOffset, offset),
      }
    : pdfPosition
  const title = nodeTitle(node)
  const tabs: [Tab, typeof BookOpen, string][] = [
    ['statement', BookOpen, node.sectionType ? '本节概览' : '结论'],
    ['conditions', ListChecks, '依赖关系'],
    ['proof', Route, node.sectionType ? '原文推导' : node.proofSections ? '证明路线' : '原文证明'],
  ]
  return (
    <aside
      className={'reader ' + (pdf ? 'pdf-reader ' : '') + (big ? 'wide' : '')}
      aria-label="节点详情"
    >
      <div
        className={pdf && node.title === node.label ? 'reader-head compact-head' : 'reader-head'}
      >
        <div className="reader-tools">
          {back && (
            <button className="icon-button" onClick={back} title="返回上一次阅读位置">
              <ArrowLeft size={18} />
            </button>
          )}
          <Badge node={node} main={paper.mainId} />
          <div className="grow" />
          <AskReader
            key={path}
            {...ask}
            body={body}
            askCrop={askCrop}
            paper={paper}
            node={node}
            links={links}
            pdf={!!pdf}
          />
          {copied && <small>已复制</small>}
          <button
            className="icon-button"
            title={
              pdf
                ? '复制文字层，公式请核对原页'
                : tab === 'proof'
                  ? node.proofSections
                    ? '复制证明路线'
                    : '复制证明'
                  : '复制原文'
            }
            onClick={copy}
          >
            {copied ? <Check size={16} /> : <Copy size={16} />}
          </button>
          <button
            className="icon-button expand"
            title={big ? '缩小阅读区' : '放大阅读区'}
            onClick={expand}
          >
            {big ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
          </button>
          <button className="icon-button" title="关闭详情" onClick={close}>
            <X size={19} />
          </button>
        </div>
        <h1>
          <Rich text={title} />
        </h1>
        <div className="tabs">
          {tabs.map(([key, Icon, text]) => (
            <button key={key} onClick={() => choose(node.id, key)} aria-pressed={tab === key}>
              <Icon size={16} />
              {text}
            </button>
          ))}
        </div>
      </div>
      <div
        className="reader-body"
        ref={body}
        onScroll={(e) => positions.current.set(path, e.currentTarget.scrollTop)}
      >
        {pdf && (
          <a
            className="source"
            href={pdf + '#page=' + (currentPage || 1)}
            target="_blank"
            rel="noreferrer"
          >
            查看 PDF 原文{currentPage ? ' · 第 ' + currentPage + ' 页' : ''}
            <ArrowUpRight size={14} />
          </a>
        )}
        {!!missing.length && (
          <button className="tex-notice" onClick={supplement}>
            <span>
              未识别的命令　
              <code>
                {missing.slice(0, 3).join('、')}
                {missing.length > 3 ? ' 等' : ''}
              </code>
            </span>
            <b>
              补充定义 <ChevronRight size={14} />
            </b>
          </button>
        )}
        {tab === 'statement' && (
          <>
            {!curated && (
              <section className="conclusion">
                <h3>
                  <ListChecks size={17} />
                  {node.sectionType ? '本节要点' : '结论摘录'}
                  <small
                    className="map-model ellipsis"
                    title={generatedSummary ? paper.mapModel : undefined}
                  >
                    {generatedSummary ? (paper.mapModel || 'AI') + ' · 摘录' : '本地提取'}
                  </small>
                </h3>
                {node.summary?.trim() ? (
                  <Markdown text={node.summary} {...links} />
                ) : (
                  <p>未能提取简短结论，请核对下方原文。</p>
                )}
                <div className={'analyze' + (busy ? ' pending' : '')}>
                  <span role="status">
                    {busy ? (
                      <>
                        <LoaderCircle size={14} className="spin" />
                        {activeLabel || '正在解读当前节点…'}
                      </>
                    ) : explained ? (
                      <>
                        {node.detailCached && <strong className="cached">本地缓存</strong>}
                        <span className="ellipsis" title={model}>
                          {model || 'AI'} · 请核对
                        </span>
                      </>
                    ) : (
                      '按需查看直观理解与作用'
                    )}
                  </span>
                  {busy ? (
                    <button className="text-button" onClick={cancel}>
                      停止
                    </button>
                  ) : (
                    <button className="text-button" onClick={analyze}>
                      <Sparkles size={14} />
                      {node.detailError
                        ? '重试解读'
                        : explained
                          ? '重新解读'
                          : node.sectionType
                            ? '解读本节'
                            : '解读当前节点'}
                    </button>
                  )}
                </div>
                {!busy && node.detailError && (
                  <div className="ai-problem detail-error" role="alert">
                    {node.detailError}
                  </div>
                )}
              </section>
            )}
            {!!aiNotes?.length && <div className="ai-problem">{aiNotes.join(' ')}</div>}
            {!curated && detail}
            <section className="statement">
              <h3>
                <FileText size={17} />
                {node.sectionType ? '本节标题' : '原文表述'}
              </h3>
              {viewPdf && !node.sectionType ? (
                <>
                  <PdfSource
                    onCrop={onCrop}
                    key={path}
                    {...pdfPosition}
                    pdf={pdf!}
                    paper={paper}
                    node={node}
                    proof={false}
                    equation={number}
                    choose={choose}
                  />
                  <Transcript label="查看文字层" key={node.id}>
                    {transcript}
                  </Transcript>
                </>
              ) : (
                transcript
              )}
            </section>
            {curated && detail}
            {primary && !paper.mapModel && paper.structure?.overview && (
              <details key={node.id} className="overview">
                <summary>
                  <Route size={17} />
                  全文脉络
                  <ChevronRight size={15} />
                </summary>
                <Markdown text={paper.structure.overview} {...links} />
              </details>
            )}
            {!inlineProof && (
              <button className="continue" onClick={() => choose(node.id, 'proof')}>
                {node.proofSections
                  ? '查看证明路线'
                  : node.sectionType
                    ? '查看原文推导'
                    : '查看原文证明'}
                <ArrowRight size={16} />
              </button>
            )}
          </>
        )}
        {tab === 'conditions' && (
          <Conditions loc={loc} paper={paper} node={node} visit={visit} choose={choose} />
        )}
        {(tab === 'proof' || inlineProof) && (
          <section className="proof" key={node.id}>
            {node.proofSections ? (
              <RouteIndex {...{ node, paper, choose }} />
            ) : (
              <h3>
                <FileText size={17} />
                {node.sectionType ? '本节原文' : '原文证明'}
                {!!node.proof.length && (
                  <small className="select-hint">
                    {pdf && node.proofPage ? '可框选公式或划选文字' : '划选文字，右键问 AI'}
                  </small>
                )}
              </h3>
            )}
            {!node.proofSections && !node.proof.length && (
              <>
                <p className="proof-gap">
                  未找到这条结论的单独证明。论文可能只引述了已有结果，也可能未能自动定位。请核对原文。
                </p>
                {node.leadIn && (
                  <p className="pdf-attribution">
                    原文引入这条结论时写道
                    <br />
                    <Rich text={node.leadIn} {...links} />
                  </p>
                )}
                {viewPdf && (
                  <PdfSource
                    onCrop={onCrop}
                    key={path}
                    {...pdfPosition}
                    pdf={pdf!}
                    paper={paper}
                    node={node}
                    proof={false}
                    choose={choose}
                  />
                )}
              </>
            )}
            {!!node.proof.length && (
              <>
                <EquationBasis node={node} choose={choose} locations={loc} />
                {pdf && node.proofPage ? (
                  <>
                    <PdfSource
                      onCrop={onCrop}
                      key={path + '/proof'}
                      {...proofPosition}
                      pdf={pdf!}
                      paper={paper}
                      node={node}
                      proof
                      equation={number}
                      choose={choose}
                    />
                    <Transcript key={node.id} label="查看证明文字层">
                      {proofBlocks}
                    </Transcript>
                  </>
                ) : (
                  <>
                    {proofBlocks}
                    <div className="qed">□</div>
                  </>
                )}
              </>
            )}
          </section>
        )}
      </div>
    </aside>
  )
}
