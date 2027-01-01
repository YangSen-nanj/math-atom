import { useEffect, useImperativeHandle, useRef, useState, type RefObject } from 'react'
import {
  ChevronLeft,
  ChevronRight,
  Copy,
  LoaderCircle,
  MessageCircle,
  PencilLine,
  Quote,
  Send,
  Settings2,
  Scan,
  Type,
  Sparkles,
  Square,
  X,
} from 'lucide-react'
import { Markdown } from './Markdown'
import { Rich } from './Math'
import { ready, type Settings, type Paper, type Provider, type Result } from './types'
import type { RichProps } from './Math'
import { records, modelHeaders } from './read'
import { inReader, passage, askPayload, type Passage } from './selection'
import './ask.css'

export type Entry = {
  id: number
  pass: Passage
  question: string
  model: string
  started: number
  answer?: string
  error?: string
}
export type SavedQuestion = Pick<Entry, 'pass' | 'question' | 'model'> & {
  node: string
  answer: string
}
type Reply = {
  done?: boolean
  model?: string
  answer?: string
  error?: string
}

// Keep a submitted question with the originating node even if the reader
// switches papers. Headers and original files are never part of the log.
export function useQuestions() {
  const [log, update] = useState<Record<string, Entry[]>>({})
  const serial = useRef(0)
  const running = useRef(new Map<string, AbortController>())
  function submit(
    owner: string,
    pass: Passage,
    question: string,
    payload: ReturnType<typeof askPayload>,
    settings: Settings,
    retry?: number,
  ) {
    if (running.current.has(owner)) return
    const controller = new AbortController()
    running.current.set(owner, controller)
    const id = ++serial.current
    const entry = {
      id,
      pass,
      question,
      model: settings.model,
      started: Date.now(),
    }
    update((all) => ({
      ...all,
      [owner]: [entry, ...(all[owner] || []).filter((e) => e.id !== retry)],
    }))
    function finish(result: Partial<Entry>) {
      update((all) => ({
        ...all,
        [owner]: all[owner].map((e) => (e.id === id ? { ...e, ...result } : e)),
      }))
    }
    async function run() {
      try {
        const res = await fetch('/api/ask', {
          method: 'POST',
          signal: controller.signal,
          headers: { 'Content-Type': 'application/json', ...modelHeaders(settings) },
          body: JSON.stringify(payload),
        })
        if (!res.ok || !res.body) {
          const err = await res.json().catch(() => ({}))
          finish({
            error: typeof err.detail === 'string' ? err.detail : '发送失败，请检查模型设置。',
          })
          return
        }
        for await (const item of records<Reply>(res.body)) {
          controller.signal.throwIfAborted()
          if (item.error) {
            finish({ error: item.error })
            return
          }
          if (item.done && item.answer?.trim()) {
            finish({ answer: item.answer, model: item.model || entry.model })
            return
          }
        }
        throw new Error()
      } catch {
        finish({
          error: controller.signal.aborted
            ? '已停止等待。问题已保留。'
            : '连接中断，问题已保留。请检查网络或模型设置。',
        })
      } finally {
        running.current.delete(owner)
      }
    }
    void run()
    return id
  }
  function restore(paperId: string, saved: SavedQuestion[]) {
    const rows: Record<string, Entry[]> = {}
    for (const { node, pass, question, model, answer } of saved) {
      const owner = JSON.stringify([paperId, node])
      ;(rows[owner] ??= []).push({
        pass,
        question,
        model,
        answer,
        id: ++serial.current,
        started: Date.now(),
      })
    }
    update((all) => ({ ...all, ...rows }))
  }
  function snapshot(paper: Paper): SavedQuestion[] {
    return [...paper.nodes.map((n) => n.id), 'original'].flatMap((node) =>
      (log[JSON.stringify([paper.id, node])] || []).flatMap(({ pass, question, model, answer }) =>
        answer ? [{ node, pass, question, model, answer }] : [],
      ),
    )
  }
  return {
    log,
    submit,
    restore,
    snapshot,
    stop: (owner: string) => running.current.get(owner)?.abort(),
  }
}

export type AskOptions = {
  settings: Settings
  provider?: Provider
  config: () => void
  questions: ReturnType<typeof useQuestions>
}
type Props = AskOptions & {
  body: RefObject<HTMLDivElement | null>
  askCrop: RefObject<((pass: Passage) => void) | null>
  paper: Paper
  node: Result
  links: Required<Pick<RichProps, 'numbers' | 'onRef' | 'onNode' | 'nodes'>>
  pdf: boolean
}
type Menu = { x: number; y: number; range: Range }
type Draft = { pass: Passage; question: string }
const waiting = (e?: Entry) => !!e && !e.error && !e.answer

function Waiting({ entry, stop }: { entry: Entry; stop: () => void }) {
  const [time, tick] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <div className="ask-wait" role="status">
      <LoaderCircle className="spin" size={17} />
      <span className="ellipsis">
        {entry.model} {entry.pass.crop && !entry.pass.crop.asText ? '正在识图解读' : '正在解读'}
      </span>
      <time>{Math.max(0, Math.floor((time - entry.started) / 1000))} 秒</time>
      <button className="ask-stop" onClick={stop}>
        <Square size={11} fill="currentColor" />
        停止
      </button>
    </div>
  )
}

function CropPreview({ pass, update }: { pass: Passage; update?: (pass: Passage) => void }) {
  const crop = pass.crop!
  return (
    <div className="ask-crop">
      <div className="ask-crop-preview">
        <img src={crop.image} alt={'原文第 ' + pass.page + ' 页的框选区域'} />
      </div>
      {update && (
        <div className="ask-crop-modes" role="group" aria-label="发送方式">
          <button
            aria-pressed={!crop.asText}
            onClick={() => update({ ...pass, crop: { ...crop, asText: false } })}
          >
            <Scan size={15} /> 识图提问
          </button>
          <button
            aria-pressed={crop.asText}
            onClick={() => update({ ...pass, crop: { ...crop, asText: true } })}
          >
            <Type size={15} /> 仅发文字
          </button>
        </div>
      )}
      {crop.asText ? (
        update ? (
          <>
            <textarea
              className="ask-crop-text"
              aria-label="校正框内文字"
              value={pass.selection}
              rows={3}
              placeholder="未提取到文字，请手动输入或切换到识图提问。"
              onChange={(e) => update({ ...pass, selection: e.target.value })}
            />
            <div className="ask-crop-info">图片仅供核对。可直接校正文字，注意上下标和分式。</div>
          </>
        ) : (
          <blockquote className="ask-quote">{pass.selection}</blockquote>
        )
      ) : (
        <>
          {update && (
            <div className="ask-crop-info">
              模型先转写图中公式，再解答问题。若模型不支持图片，请选「仅发文字」。
            </div>
          )}
          {!!pass.selection && (
            <details className="ask-crop-layer">
              <summary>随图附带的框内文字</summary>
              <blockquote className="ask-quote">{pass.selection}</blockquote>
            </details>
          )}
        </>
      )}
    </div>
  )
}

export function AskReader({
  questions,
  settings,
  provider,
  config,
  body,
  askCrop,
  paper,
  node,
  links,
  pdf,
}: Props) {
  const owner = JSON.stringify([paper.id, node.id])
  const entries = questions.log[owner] || []
  const [active, show] = useState<number>()
  const [draft, setDraft] = useState<Draft>()
  const [editing, edit] = useState(false)
  const [menu, setMenu] = useState<Menu>()
  const [copyFailed, setCopyFailed] = useState(false)
  const field = useRef<HTMLTextAreaElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const source = useRef<{ range: Range; id?: number } | undefined>(undefined)
  const index = entries.findIndex((e) => e.id === active)
  const current = entries[index]
  const busy = entries.some(waiting)
  const pass = draft?.pass || current?.pass
  const vision = !!pass?.crop && !pass.crop.asText
  const question = draft?.question ?? current?.question ?? ''
  const done = !!current?.answer
  const pending = waiting(current)
  const close = () => {
    show(undefined)
    setDraft(undefined)
    edit(false)
  }
  useEffect(() => {
    const selected = source.current
    if (
      !pass ||
      !selected ||
      selected.id !== active ||
      !CSS.highlights ||
      typeof Highlight === 'undefined'
    )
      return
    CSS.highlights.set('question-source', new Highlight(selected.range))
    return () => {
      CSS.highlights.delete('question-source')
    }
  }, [active, !!pass, pass?.selection])
  function open(entry: Entry) {
    show(entry.id)
    setDraft(undefined)
    edit(false)
  }
  function begin(next: Passage, question = '') {
    show(undefined)
    setDraft({ pass: next, question })
    edit(false)
  }
  useImperativeHandle(
    askCrop,
    () => (next) => {
      source.current = undefined
      setMenu(undefined)
      begin(next)
    },
    [],
  )
  useEffect(() => {
    if (
      pass &&
      !pending &&
      !done &&
      !editing &&
      (!pass.crop || !matchMedia('(pointer: coarse)').matches)
    )
      field.current?.focus({ preventScroll: true })
    if (panel.current) panel.current.scrollTop = 0
  }, [active, !!pass, pass?.crop?.image, editing, pending, done])
  useEffect(() => {
    const root = body.current!
    let timer = 0
    function hide() {
      clearTimeout(timer)
      setMenu(undefined)
    }
    function place(range: Range, x: number, y: number) {
      const left = Math.max(8, Math.min(innerWidth - 173, x - 76))
      const top = Math.max(8, Math.min(innerHeight - 55, y))
      setCopyFailed(false)
      setMenu({ range, x: left, y: top })
    }
    function changed() {
      clearTimeout(timer)
      timer = window.setTimeout(() => {
        const range = inReader(root)
        if (!range) {
          setMenu(undefined)
          return
        }
        const rects = range.getClientRects()
        const last = rects[rects.length - 1]
        if (!last || last.bottom < 0 || last.top > innerHeight) return hide()
        place(range, last.right, last.bottom + 57 > innerHeight ? last.top - 53 : last.bottom + 9)
      }, 120)
    }
    function rightClick(e: MouseEvent) {
      const range = inReader(root)
      if (!range) return
      e.preventDefault()
      clearTimeout(timer)
      const box = range.getBoundingClientRect()
      const x = e.clientX || box.left,
        y = e.clientY || box.bottom
      // Place the menu clear of short passages, including tall fractions.
      if (box.height < 180 && box.bottom + 58 < innerHeight) place(range, x, box.bottom + 9)
      else if (box.height < 180 && box.top > 54) place(range, x, box.top - 53)
      else place(range, x, y + 59 > innerHeight ? y - 53 : y + 10)
    }
    function outside(e: PointerEvent) {
      if (!(e.target as Element)?.closest('.ask-selection-menu') && e.button !== 2 && !e.ctrlKey)
        hide()
    }
    root.addEventListener('contextmenu', rightClick)
    root.addEventListener('scroll', hide, true)
    document.addEventListener('pointerdown', outside)
    document.addEventListener('selectionchange', changed)
    window.addEventListener('resize', hide)
    return () => {
      clearTimeout(timer)
      root.removeEventListener('contextmenu', rightClick)
      root.removeEventListener('scroll', hide, true)
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('selectionchange', changed)
      window.removeEventListener('resize', hide)
    }
  }, [body])
  useEffect(() => {
    function escape(e: KeyboardEvent) {
      if (e.key !== 'Escape' || e.isComposing || document.querySelector('dialog[open]')) return
      if (menu) {
        setMenu(undefined)
        getSelection()?.removeAllRanges()
      } else if (pass) close()
      else return
      e.preventDefault()
      e.stopPropagation()
    }
    document.addEventListener('keydown', escape, true)
    return () => document.removeEventListener('keydown', escape, true)
  }, [menu, !!pass])
  function pick() {
    if (!menu) return
    // A selection may grow while the menu's debounced position is pending.
    // Use the final range, falling back when tapping has collapsed it.
    const range = (body.current && inReader(body.current)) || menu.range
    const selection = passage(range.cloneRange(), pdf)
    setMenu(undefined)
    getSelection()?.removeAllRanges()
    if (selection.selection) {
      source.current = { range }
      begin(selection)
    }
  }
  async function copy() {
    if (!menu) return
    try {
      const range = (body.current && inReader(body.current)) || menu.range
      await navigator.clipboard.writeText(passage(range.cloneRange(), pdf).selection)
      setMenu(undefined)
    } catch {
      setCopyFailed(true)
    }
  }
  const valid = ready(settings, provider)
  const tooLong = !!pass && Array.from(pass.selection).length > 12000
  const canSend =
    !busy && !done && valid && (vision || !!pass?.selection.trim()) && !tooLong && !editing
  function send() {
    if (!pass || !canSend) return
    const payload = askPayload(paper, node, pass, question, links.numbers)
    const id = questions.submit(
      owner,
      pass,
      question,
      payload,
      settings,
      current?.error ? current.id : undefined,
    )
    if (id !== undefined) {
      if (source.current && source.current.id === active) source.current.id = id
      setDraft(undefined)
      show(id)
    }
  }
  return (
    <>
      {!!entries.length && (
        <button className="ask-log" onClick={() => open(entries[0])} title="本节点的问答记录">
          {busy ? <LoaderCircle className="spin" size={14} /> : <MessageCircle size={14} />}问答{' '}
          {entries.length}
        </button>
      )}
      {menu && (
        <div
          className="ask-selection-menu"
          role="group"
          aria-label="选段操作"
          style={{ left: menu.x, top: menu.y }}
          onMouseDown={(e) => e.preventDefault()}
        >
          <button onClick={pick}>
            <Sparkles size={15} />问 AI
          </button>
          <button onClick={copy}>
            <Copy size={14} />
            {copyFailed ? '⌘ / Ctrl+C' : '复制'}
          </button>
        </div>
      )}
      {pass && (
        <div
          className="ask-panel"
          role="dialog"
          aria-label={pass.crop ? '框选问答' : '选段问答'}
          ref={panel}
        >
          <div className="ask-head">
            <span className="ask-icon">
              <Sparkles size={17} />
            </span>
            <strong>{pass.crop ? '框选问答' : '选段问答'}</strong>
            <span className="grow" />
            {current && entries.length > 1 && (
              <div className="ask-history">
                <button
                  className="icon-button"
                  title="上一条问答"
                  disabled={index === entries.length - 1}
                  onClick={() => open(entries[index + 1])}
                >
                  <ChevronLeft size={15} />
                </button>
                {entries.length - index} / {entries.length}
                <button
                  className="icon-button"
                  title="下一条问答"
                  disabled={index === 0}
                  onClick={() => open(entries[index - 1])}
                >
                  <ChevronRight size={15} />
                </button>
              </div>
            )}
            <button className="icon-button ask-close" title="关闭问答" onClick={close}>
              <X size={18} />
            </button>
          </div>
          <div className="ask-content">
            <div className="ask-meta">
              <Quote size={14} />
              <span className="ellipsis">
                {node.label}
                {pass.page && ' · 第 ' + pass.page + ' 页'}
              </span>
              <span className="grow" />
              {pass.crop && (pending || done) && <span>{vision ? '识图提问' : '仅发文字'}</span>}
              {!pass.crop && !pending && !done && (
                <button onClick={() => edit(!editing)}>
                  <PencilLine size={13} />
                  {editing ? '完成校正' : '校正选段'}
                </button>
              )}
            </div>
            {pass.crop ? (
              <CropPreview
                pass={pass}
                update={pending || done ? undefined : (next) => setDraft({ question, pass: next })}
              />
            ) : editing ? (
              <textarea
                className="ask-edit"
                aria-label="校正选段"
                autoFocus
                value={pass.selection}
                onChange={(e) =>
                  setDraft({ question, pass: { ...pass, selection: e.target.value } })
                }
              />
            ) : (
              <blockquote className="ask-quote">
                {!pdf && pass.selection.length <= 3000 ? (
                  <Rich text={pass.selection} />
                ) : (
                  pass.selection
                )}
              </blockquote>
            )}
            {done ? (
              <>
                <div className="ask-question">{question || '请详细解释所选内容。'}</div>
                <div className="ask-by">
                  <Sparkles size={14} />
                  <strong className="ellipsis">{current.model}</strong>
                </div>
                <div className="ask-cite-note">模型解读 · 请核对原文</div>
                <div className="ask-answer">
                  <Markdown
                    text={current.answer}
                    {...links}
                    onRef={(num) => {
                      close()
                      links.onRef(num)
                    }}
                    onNode={(id) => {
                      close()
                      links.onNode(id)
                    }}
                  />
                </div>
                <button
                  className="ask-again secondary"
                  onClick={() => {
                    if (source.current?.id === active && source.current)
                      source.current.id = undefined
                    begin(pass, question)
                  }}
                >
                  <MessageCircle size={15} />
                  就此选段再问
                </button>
              </>
            ) : pending && current ? (
              <>
                <div className="ask-question">{question || '请详细解释所选内容。'}</div>
                <Waiting entry={current} stop={() => questions.stop(owner)} />
              </>
            ) : (
              <>
                {tooLong && (
                  <div className="ask-error" role="alert">
                    请将选段缩短至 12000 字以内。
                  </div>
                )}
                {pdf && !pass.crop && (
                  <div className="ask-warning">PDF 文字层可能丢失上下标和分式，请核对选段。</div>
                )}
                <label className="ask-label">
                  你的问题 <span>选填</span>
                  <textarea
                    rows={3}
                    ref={field}
                    value={question}
                    maxLength={2000}
                    placeholder="想弄懂哪一步？留空则详细解释所选内容。"
                    onKeyDown={(e) => {
                      if (
                        (e.metaKey || e.ctrlKey) &&
                        e.key === 'Enter' &&
                        !e.nativeEvent.isComposing
                      ) {
                        e.preventDefault()
                        send()
                      }
                    }}
                    onChange={(e) => setDraft({ pass, question: e.target.value })}
                  />
                </label>
                {current?.error &&
                  (!draft || draft.pass.crop?.asText === current.pass.crop?.asText) && (
                    <div className="ask-error" role="alert">
                      {current.error}
                    </div>
                  )}
                {busy && <div className="ask-warning">本节点还有问题正在解读，请稍候。</div>}
                {!valid && <div className="ask-error">请先在模型设置中填写模型名称和密钥。</div>}
                <div className="ask-actions">
                  <button title="模型设置" className="ask-model" onClick={config}>
                    <Settings2 size={15} />
                    <span className="ellipsis">{settings.model || '模型设置'}</span>
                  </button>
                  <button
                    className="primary ask-send"
                    onClick={send}
                    disabled={!canSend}
                    title="发送问题（⌘ / Ctrl + Enter）"
                  >
                    <Send size={15} />
                    发送
                  </button>
                </div>
                <div className="ask-note">
                  向{provider?.name || '所选服务'}发送
                  {vision ? (pass.selection ? '框内图片及文字' : '框内图片') : '选段文字'}
                  、问题、标题、节点表述{!pass.crop && '、邻近文字'}
                  与相关公式。每次发送最多调用一次模型。
                  {settings.provider !== 'local' && '可能计费。'}
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </>
  )
}
