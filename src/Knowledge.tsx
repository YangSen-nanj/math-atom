import { useEffect, useRef, useState } from 'react'
import { BookOpen, ChevronRight, Search } from 'lucide-react'
import { TexContext } from './Math'
import { Markdown } from './Markdown'
import { Modal } from './Dialogs'
import type { KnowledgeTrace } from './types'
import './knowledge.css'

type Card = {
  id: string
  title: string
  tags: string[]
  locator: string
  conditions: string
  cue: string
  steps: string[]
  result: string
  boundary: string
  tip: string
  next: string[]
  details?: string
}
export type Catalogue = {
  version: string
  count: number
  packs: { source: string; citation: string; cards: Card[] }[]
}

export function KnowledgeBadge({ trace }: { trace: KnowledgeTrace }) {
  const [target, view] = useState('')
  if (!trace.hits.length)
    return (
      <div className="makb-trace" title={trace.version}>
        MAKB {trace.enabled ? '开启 · 未匹配到方法' : '关闭'}
      </div>
    )
  return (
    <TexContext.Provider value={{}}>
      <details className="makb-trace matched">
        <summary>
          <BookOpen size={14} />
          MAKB 已附 {trace.hits.length} 条方法 <ChevronRight size={14} />
        </summary>
        {trace.hits.map((h) => (
          <div key={h.id}>
            <button onClick={() => view(h.id)}>
              {h.id} · {h.title} <ChevronRight size={13} />
            </button>
            <small>匹配依据　{h.reason}</small>
            <Markdown text={h.tip} />
          </div>
        ))}
        <small>MAKB {trace.version} · 上方是本次发给模型的提示，具体使用情况请核对解读。</small>
      </details>
      {target && <Library initial={target} close={() => view('')} />}
    </TexContext.Provider>
  )
}

export function Library({ close, initial }: { close: () => void; initial?: string }) {
  const [data, set] = useState<Catalogue>()
  const [error, fail] = useState(false)
  useEffect(() => {
    const request = new AbortController()
    fetch('/api/makb', { signal: request.signal })
      .then((r) => {
        if (!r.ok) throw Error()
        return r.json()
      })
      .then(set)
      .catch(() => {
        if (!request.signal.aborted) fail(true)
      })
    return () => request.abort()
  }, [])
  return (
    <Modal title="MAKB · 证明原子库" close={close}>
      {data ? (
        <Explorer data={data} initial={initial} />
      ) : (
        <p>{error ? '原子库加载失败，请检查 knowledge 文件夹。' : '正在读取本地原子库…'}</p>
      )}
    </Modal>
  )
}

function normalize(s: string) {
  return s
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f\s–-]/g, '')
}

export function Explorer({ data, initial }: { data: Catalogue; initial?: string }) {
  const [query, search] = useState('')
  const [source, filter] = useState('')
  const [id, select] = useState(initial || '')
  const article = useRef<HTMLElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const all = data.packs.flatMap((p) =>
    p.cards.map((c) => ({ ...c, source: p.source, citation: p.citation })),
  )
  const rows = all.filter(
    (c) =>
      (!source || source === c.source) &&
      (!query ||
        normalize(
          [
            c.id,
            c.title,
            c.tags.join(' '),
            c.cue,
            c.tip,
            c.steps.join(' '),
            c.conditions,
            c.result,
            c.boundary,
            c.locator,
            c.details || '',
          ].join(' '),
        ).includes(normalize(query))),
  )
  const card =
    rows.find((c) => c.id === id) ||
    rows.find((c) => normalize(c.id) === normalize(query)) ||
    rows[0]
  function jump(to: string) {
    search('')
    filter('')
    select(to)
  }
  useEffect(() => {
    article.current?.scrollTo(0, 0)
    list.current?.querySelector('button[aria-current="true"]')?.scrollIntoView({ block: 'nearest' })
  }, [card?.id])
  return (
    <TexContext.Provider value={{}}>
      <div className="kb">
        <div className="kb-search">
          <label>
            <Search size={16} />
            <input
              type="search"
              aria-label="检索原子"
              placeholder="搜索方法或编号"
              value={query}
              onChange={(e) => {
                search(e.target.value)
                select('')
              }}
            />
          </label>
          <select
            aria-label="按来源筛选"
            value={source}
            onChange={(e) => {
              filter(e.target.value)
              select('')
            }}
          >
            <option value="">全部来源 · {data.count}</option>
            {data.packs.map((p) => (
              <option key={p.source} value={p.source}>
                {p.source} · {p.cards.length}
              </option>
            ))}
          </select>
        </div>
        <div className="kb-content">
          <div className="kb-index" ref={list}>
            {rows.map((c) => (
              <button key={c.id} aria-current={card?.id === c.id} onClick={() => select(c.id)}>
                <b>{c.id}</b>
                {c.title}
              </button>
            ))}
            {!rows.length && <p>未找到匹配的原子</p>}
          </div>
          {card ? (
            <article ref={article} key={card.id} className="kb-detail">
              <div className="kb-label">
                {card.id}　/　{card.source}
              </div>
              <h3>{card.title}</h3>
              <Markdown text={card.cue} />
              <div className="kb-box">
                <h4>发给模型的方法提示</h4>
                <Markdown text={card.tip} />
              </div>
              <h4>适用条件</h4>
              <Markdown text={card.conditions} />
              <h4>推导步骤</h4>
              <ol>
                {card.steps.map((s, i) => (
                  <li key={i}>
                    <Markdown text={s} />
                  </li>
                ))}
              </ol>
              <h4>得到什么</h4>
              <Markdown text={card.result} />
              <div className="kb-box caveat">
                <h4>何时不能直接用</h4>
                <Markdown text={card.boundary} />
              </div>
              {card.details && (
                <details>
                  <summary>展开完整推导与迁移自测</summary>
                  <Markdown text={card.details} />
                </details>
              )}
              <h4>来源与定位</h4>
              <p>{card.locator}</p>
              <small>{card.citation}</small>
              {!!card.next.length && (
                <>
                  <h4>相关方法</h4>
                  {card.next.map((n) => (
                    <button className="kb-link" key={n} onClick={() => jump(n)}>
                      {n} · {all.find((c) => c.id === n)?.title} <ChevronRight size={15} />
                    </button>
                  ))}
                </>
              )}
              <div className="kb-tags">
                {card.tags.map((t) => (
                  <button
                    key={t}
                    onClick={() => {
                      search(t)
                      filter('')
                      select('')
                    }}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </article>
          ) : (
            <div className="kb-empty">
              <button className="secondary" onClick={() => jump('')}>
                重置筛选
              </button>
            </div>
          )}
        </div>
        <div className="kb-meta">
          MAKB {data.version}　·　{rows.length} / {data.count} 张　·　AI 整理，待人工核验
        </div>
      </div>
    </TexContext.Provider>
  )
}
