import type { Archive } from './archive'
import { Original } from './Original'
import { SaveDialog } from './SaveDialog'
import { useAnalysis, describeStep } from './useAnalysis'
import { AnalysisBar } from './AnalysisBar'
import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  AlertCircle,
  ArrowLeft,
  Check,
  ChevronDown,
  CircleHelp,
  Download,
  FileText,
  Database,
  BookOpen,
  FolderOpen,
  Save,
  LoaderCircle,
  Settings2,
  Sparkles,
  Upload,
  X,
} from 'lucide-react'
import '@fontsource-variable/manrope'
import {
  type Paper,
  type Provider,
  type Settings,
  type Choose,
  type Tab,
  type Citation,
  sampleId,
  ranked,
  ready,
} from './types'
import { TexSettings, usePaperTex } from './TexSettings'
import { TexContext } from './Math'
import { Graph } from './Graph'
import { Reader } from './Reader'
import { Help, Models, Uploader, Modal } from './Dialogs'
import './styles.css'
import { CacheDialog } from './CacheDialog'
import { useQuestions } from './Ask'
import './workspace.css'
import './themes.css'

type Location = { id: string; tab: Tab; equation?: string }
type Popup =
  | 'tex'
  | 'cache'
  | 'save'
  | 'resume'
  | 'upload'
  | 'settings'
  | 'help'
  | 'warnings'
  | 'analyze'
  | null

function App({ demo, providers }: { demo: Paper; providers: Provider[] }) {
  const [papers, setPapers] = useState<Paper[]>([demo])
  const [stack, setStack] = useState([demo.id])
  const paper = papers.find((p) => p.id === stack.at(-1))!
  const tex = usePaperTex(paper)
  const [locations, setLocations] = useState<Location[]>([{ id: demo.mainId, tab: 'statement' }])
  const loc = locations.at(-1)
  const node = paper.nodes.find((n) => n.id === loc?.id)
  const [open, setOpen] = useState(window.innerWidth > 820)
  const [wide, setWide] = useState(false)
  const [dialog, show] = useState<Popup>(null)
  const [ref, setRef] = useState<Citation>()
  const [menu, toggle] = useState(false)
  const menuEl = useRef<HTMLDivElement>(null)
  const [settings, configure] = useState<Settings>({
    enabled: true,
    makb: false,
    provider: providers[0].id,
    model: providers[0].model,
    key: '',
    effort: providers[0].defaultEffort,
    timeout: 600,
  })
  const [configuring, edit] = useState(false)
  const [original, setOriginal] = useState(false)
  const pages = useRef(new Map<string, number>())
  const questions = useQuestions()
  useEffect(() => {
    document.documentElement.dataset.theme = settings.provider
  }, [settings.provider])
  const [message, notify] = useState('')
  const analysis = useAnalysis(setPapers, notify)
  const active = Object.values(analysis.jobs).filter((j) => j.paperId === paper.id)
  const current = active.find((j) => j.nodeId === node?.id)
  const job = current || active[0]
  const stopActive = () => {
    if (job) analysis.stop(job)
  }
  const busy = !!current
  const selectedProvider = providers.find((p) => p.id === settings.provider)
  const lastRoot = useRef({ id: paper.id, mainId: paper.mainId })
  useEffect(() => {
    const previous = lastRoot.current
    if (previous.id === paper.id && previous.mainId !== paper.mainId) {
      setLocations((history) =>
        history.length === 1 && history[0].id === previous.mainId && history[0].tab === 'statement'
          ? [{ id: paper.mainId, tab: 'statement' }]
          : history,
      )
    }
    lastRoot.current = { id: paper.id, mainId: paper.mainId }
  }, [paper.id, paper.mainId])
  const pdfs = useRef(new Map<string, string>())
  const [dismiss, setDismiss] = useState(false)
  useEffect(() => {
    if (!message) return
    const id = setTimeout(() => notify(''), 3600)
    return () => clearTimeout(id)
  }, [message])
  useEffect(() => {
    function onClick(e: PointerEvent) {
      if (!menuEl.current?.contains(e.target as Node)) toggle(false)
    }
    function onKey(e: KeyboardEvent) {
      if (
        e.defaultPrevented ||
        e.key !== 'Escape' ||
        dialog ||
        document.querySelector('dialog[open]') ||
        (e.target as Element).tagName === 'INPUT'
      )
        return
      if (menu) toggle(false)
      else if (original) setOriginal(false)
      else setOpen(false)
    }
    window.addEventListener('pointerdown', onClick)
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('pointerdown', onClick)
      window.removeEventListener('keydown', onKey)
    }
  }, [menu, dialog, original])
  const choose: Choose = (id, tab = 'statement', equation, navigateOnly = false) => {
    setOriginal(false)
    if (id !== loc?.id || tab !== loc.tab || equation !== loc.equation)
      setLocations((prev) => [...prev.slice(-50), { id, tab, equation }])
    setOpen(true)
    // Don't spend tokens on initial display, Back, graph scope or formula jumps.
    if (tab !== 'statement' || equation || navigateOnly || paper.id === sampleId) return
    const target = paper.nodes.find((n) => n.id === id)
    if (!target || paper.fromArchive) return
    if (paper.offlineProfile) void analysis.start(paper, settings, target, 'offline')
    else if (paper.autoDetail && ready(settings, selectedProvider))
      void analysis.start(paper, settings, target)
  }
  const view = useRef('')
  view.current = paper.id + ':' + loc?.id
  function explain() {
    if (!node || busy) return
    if (paper.offlineProfile && !node.modelAnnotated) {
      const target = view.current
      void analysis.start(paper, settings, node, 'offline', () => {
        if (view.current === target) show('analyze')
      })
    } else if (paper.autoDetail && !node.modelAnnotated && ready(settings, selectedProvider))
      void analysis.start(paper, settings, node)
    else show('analyze')
  }
  function go(id: string, route = [id], all = papers) {
    const to = all.find((p) => p.id === id)!
    setOriginal(false)
    setStack(route)
    setLocations([{ id: to.mainId, tab: 'statement' }])
    setOpen(window.innerWidth > 820)
    toggle(false)
    show(null)
    setDismiss(false)
  }
  function visit(r: Citation) {
    const linked = paper.links?.[r.id]
    if (linked && typeof linked === 'string') go(linked, [...stack, linked])
    else {
      setRef(r)
      show('upload')
    }
  }
  function link(id: string, all = papers) {
    if (!ref) return
    setPapers((current) =>
      [...current, ...all.filter((p) => !current.some((x) => x.id === p.id))].map((p) =>
        paper.id === p.id ? { ...p, links: { ...p.links, [ref.id]: id } } : p,
      ),
    )
    notify('已关联 ' + ref.label + '，点击文献节点进入依赖图')
    show(null)
  }
  function imported(p: Paper, file: File, enable: boolean) {
    p = ranked(p)
    analysis.originals.current.set(p.id, file)
    if (file.name.toLowerCase().endsWith('.pdf')) pdfs.current.set(p.id, URL.createObjectURL(file))
    const all = [...papers, p]
    if (ref) link(p.id, all)
    else {
      setPapers((prev) => [...prev, p])
      go(p.id, [p.id], all)
      notify(
        (p.cachedMap ? '已读取本地缓存 · ' : enable ? '已生成依赖图 · ' : '已提取 ') +
          p.nodes.length +
          (p.nodes[0]?.proofSections ? ' 个节点' : ' 个结论'),
      )
    }
  }
  function resume({ documents, position }: Archive) {
    for (const { file, paper: p, questions: history, extra } of documents) {
      analysis.originals.current.set(p.id, file)
      if (/\.pdf$/i.test(file.name)) pdfs.current.set(p.id, URL.createObjectURL(file))
      if (history.length) questions.restore(p.id, history)
      if (extra) tex.save(extra, p.id)
    }
    const all = [...papers, ...documents.map((d) => d.paper)]
    const root = documents[0].paper
    if (position.page) pages.current.set(root.id, position.page)
    if (ref) {
      link(root.id, all)
      return
    }
    setPapers((prev) => [...prev, ...documents.map((d) => d.paper)])
    go(root.id, [root.id], all)
    setLocations([{ id: position.id, tab: position.tab, equation: position.equation }])
    setOpen(true)
    setOriginal(position.original)
    notify('已恢复阅读位置和保存的结果 · 未调用模型')
  }
  const upload = () => {
    setRef(undefined)
    show('upload')
    toggle(false)
  }
  const close = () => show(null)
  const warnings = paper.warnings || []
  const unreadable = node && paper.requestEstimates?.[node.id] === 0
  return (
    <>
      <header className="app-header">
        <div className="brand">
          <img src="/atom.svg" alt="" />
          Math Atom
        </div>
        <span className="divider" />
        {stack.length > 1 && (
          <button
            className="icon-button"
            title="返回引用论文"
            onClick={() => go(stack.at(-2)!, stack.slice(0, -1))}
          >
            <ArrowLeft size={18} />
          </button>
        )}
        <div className="paper-menu" ref={menuEl}>
          <button className="paper-select" aria-expanded={menu} onClick={() => toggle(!menu)}>
            <FileText size={17} />
            <span className="ellipsis">{paper.title}</span>
            {paper.id === sampleId && <small>示例</small>}
            <ChevronDown size={15} />
          </button>
          {menu && (
            <div className="popover papers">
              <div className="menu-caption">当前会话</div>
              {papers.map((p) => (
                <button key={p.id} onClick={() => go(p.id)}>
                  <FileText size={16} />
                  <span className="ellipsis">
                    {p.title} {p.id === sampleId ? ' · 示例' : ''}
                  </span>
                  {Object.values(analysis.jobs).some((j) => j.paperId === p.id) && (
                    <LoaderCircle size={15} className="spin" />
                  )}
                  {p.id === paper.id && <Check size={16} color="var(--purple)" />}
                </button>
              ))}
              <hr />
              {paper.texMacros && (
                <button
                  className="tex-menu"
                  onClick={() => {
                    show('tex')
                    toggle(false)
                  }}
                >
                  <FileText size={16} />
                  TeX 公式设置
                </button>
              )}
              <button
                onClick={() => {
                  setRef(undefined)
                  show('resume')
                  toggle(false)
                }}
              >
                <FolderOpen size={16} /> 导入结果
              </button>
              <button
                className="cache-menu"
                onClick={() => {
                  show('cache')
                  toggle(false)
                }}
              >
                <Database size={16} /> 本地缓存
              </button>
              <button onClick={upload}>
                <Upload size={16} />
                导入新论文
              </button>
              <a href="/api/example/source" download>
                <Download size={16} />
                下载示例 TeX
              </a>
              <button
                onClick={() => {
                  show('help')
                  toggle(false)
                }}
              >
                <CircleHelp size={16} />
                阅读指南
              </button>
              {!!warnings.length && (
                <button
                  onClick={() => {
                    show('warnings')
                    toggle(false)
                  }}
                >
                  <AlertCircle size={16} />
                  查看解析提示
                </button>
              )}
            </div>
          )}
        </div>
        <div className="grow" />
        {!!warnings.length && !dismiss && (
          <div className="warning">
            <button onClick={() => show('warnings')} title="查看解析提示">
              <AlertCircle size={16} />
              <span>解析提示 ({warnings.length})</span>
            </button>
            <button onClick={() => setDismiss(true)} title="隐藏提示">
              <X size={14} />
            </button>
          </div>
        )}
        <div className="paper-tools">
          <button
            className="open-original"
            title="查看原文"
            aria-pressed={original}
            onClick={() => setOriginal((value) => !value)}
          >
            <BookOpen size={17} />
            <span>原文</span>
          </button>
          <button
            className="save-results"
            title="保存结果"
            aria-label="保存结果"
            onClick={() => show('save')}
          >
            <Save size={17} />
            <span>保存结果</span>
          </button>
        </div>
        <button className="settings" onClick={() => show('settings')} title="模型设置">
          <Settings2 size={18} />
          <span className="settings-caption">
            {job ? job.model : settings.enabled ? settings.model : '模型设置'}
          </span>
          {settings.enabled && <i />}
        </button>
        <button className="primary upload" onClick={upload} title="导入论文">
          <Upload size={16} />
          <span>导入论文</span>
        </button>
      </header>
      {job && (
        <AnalysisBar
          key={paper.id + job.started}
          job={job}
          provider={providers.find((p) => p.id === job.provider)}
          stop={stopActive}
        />
      )}
      <TexContext.Provider value={tex.context}>
        {original ? (
          <Original
            key={paper.id}
            paper={paper}
            file={analysis.originals.current.get(paper.id)}
            pdf={pdfs.current.get(paper.id)}
            choose={choose}
            close={() => setOriginal(false)}
            initialPage={pages.current.get(paper.id)}
            onPage={(n) => pages.current.set(paper.id, n)}
            ask={{ questions, settings, provider: selectedProvider, config: () => edit(true) }}
          />
        ) : (
          <div className="split">
            <Graph
              key={paper.id}
              paper={paper}
              selected={open ? node?.id : undefined}
              reading={job?.nodeId}
              choose={choose}
              visit={visit}
              help={() => show('help')}
            />
            {node && open && loc && (
              <Reader
                key={'reader:' + paper.id}
                paper={paper}
                node={node}
                tab={loc.tab}
                number={loc.equation}
                index={locations.length}
                choose={choose}
                close={() => setOpen(false)}
                back={locations.length > 1 ? () => setLocations((h) => h.slice(0, -1)) : undefined}
                visit={visit}
                analyze={explain}
                ask={{ questions, settings, provider: selectedProvider, config: () => edit(true) }}
                cancel={stopActive}
                busy={busy}
                activeLabel={current ? current.model + ' · ' + describeStep(current) : undefined}
                big={wide}
                expand={() => setWide(!wide)}
                pdf={pdfs.current.get(paper.id)}
                missing={tex.missing}
                supplement={() => show('tex')}
              />
            )}
          </div>
        )}
      </TexContext.Provider>
      {message && (
        <div className="toast" role="status">
          <Check size={17} />
          {message}
        </div>
      )}
      {dialog === 'tex' && paper.texMacros && (
        <TexSettings
          key={paper.id}
          original={paper.texMacros}
          missing={tex.missing}
          extra={tex.extra}
          close={close}
          onSave={(next) => {
            tex.save(next)
            close()
            notify(
              next.text
                ? '已应用 ' + Object.keys(next.definitions).length + ' 个补充定义'
                : '已恢复原文的数学宏',
            )
          }}
        />
      )}
      {dialog === 'save' && (
        <SaveDialog
          paper={paper}
          papers={papers}
          files={analysis.originals.current}
          history={questions.snapshot}
          extra={tex.manual}
          apiKey={settings.key.trim()}
          close={close}
          notify={notify}
          position={{
            id: loc?.id || paper.mainId,
            tab: loc?.tab || 'statement',
            equation: loc?.equation,
            original,
            page: pages.current.get(paper.id),
          }}
        />
      )}
      {dialog === 'cache' && <CacheDialog paper={paper} close={close} notify={notify} />}
      {(dialog === 'upload' || dialog === 'resume') && (
        <Uploader
          resume={resume}
          initialArchive={dialog === 'resume'}
          reference={ref}
          settings={settings}
          providers={providers}
          close={close}
          config={() => edit(true)}
          done={imported}
          others={papers.filter((p) => p.id !== paper.id)}
          link={link}
        />
      )}
      {(dialog === 'settings' || configuring) && (
        <Models
          settings={settings}
          providers={providers}
          save={(s) => {
            configure(s)
            if (configuring) edit(false)
            else close()
            notify('模型设置已更新')
          }}
          close={() => (configuring ? edit(false) : close())}
        />
      )}
      {dialog === 'analyze' && node && (
        <Modal title={(node.modelAnnotated ? '重新解读' : '解读') + node.label} close={close}>
          <p>
            {node.modelAnnotated ? '本次跳过缓存。' : ''}
            将当前节点及相关论文片段发送给 <b>{settings.model}</b>，仅生成直观理解和作用。
            依赖图和已有结论保持不变。
          </p>
          <small>
            {selectedProvider?.url} ·{' '}
            {selectedProvider?.efforts.find((e) => e.value === settings.effort)?.label} · 单次最多{' '}
            {settings.timeout / 60} 分钟
          </small>
          <div className="request-estimate">
            {unreadable
              ? '当前节点缺少可读的文字，请核对原文或导入 TeX。'
              : '通常只需一次请求，截断重试可能增加费用。' + '完整解读会保存在此浏览器。'}
          </div>
          {!ready(settings, selectedProvider) && (
            <small>请先在模型设置中填写模型名称和所需密钥。</small>
          )}
          <footer>
            <button className="text-button" onClick={() => edit(true)}>
              模型设置
            </button>
            <div className="grow" />
            <button className="secondary" onClick={close}>
              取消
            </button>
            <button
              className="primary"
              disabled={busy || !!unreadable || !ready(settings, selectedProvider)}
              onClick={() => {
                close()
                setDismiss(false)
                void analysis.start(
                  paper,
                  settings,
                  node,
                  node.modelAnnotated ? 'refresh' : 'manual',
                )
              }}
            >
              生成讲解
            </button>
          </footer>
        </Modal>
      )}
      {dialog === 'help' && <Help close={close} />}
      {dialog === 'warnings' && (
        <Modal title="解析提示" close={close}>
          <ul className="warning-list">
            {warnings.map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
          <footer>
            <button
              className="primary"
              onClick={() => {
                setDismiss(true)
                close()
              }}
            >
              知道了
            </button>
          </footer>
        </Modal>
      )}
    </>
  )
}

const root = createRoot(document.getElementById('root')!)
root.render(
  <div className="loading">
    <LoaderCircle size={22} className="spin" />
    正在加载 Math Atom
  </div>,
)
Promise.all(['/api/example', '/api/providers'].map((path) => fetch(path).then((r) => r.json())))
  .then(([demo, providers]) => {
    const services = ['local', 'qwen', 'deepseek', 'kimi', 'glm', 'openai', 'doubao']
    const choices = (providers as Provider[])
      .filter((p) => services.includes(p.id))
      .sort((a, b) => services.indexOf(a.id) - services.indexOf(b.id))
    root.render(<App demo={demo} providers={choices} />)
  })
  .catch(() =>
    root.render(
      <div className="loading">
        无法连接 Math Atom 服务。
        <button className="secondary" onClick={() => location.reload()}>
          重试
        </button>
      </div>,
    ),
  )
