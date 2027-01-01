import { loadArchive, ArchiveError, type Archive } from './archive'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  ArrowRight,
  BookOpen,
  Check,
  ChevronRight,
  CloudUpload,
  Download,
  Eye,
  EyeOff,
  FileText,
  Loader2,
  Settings2,
  X,
} from 'lucide-react'
import { ImportFailure, readArticle, type ReadingStep } from './read'
import {
  fillDetails,
  fingerprint,
  mapsFor,
  planKey,
  profile,
  rememberMap,
  restore,
  sameProfile,
  type MapEntry,
} from './localCache'
import { FirstRead } from './FirstRead'
import { ready, type Citation, type Paper, type Provider, type Settings } from './types'

export function Modal({
  title,
  children,
  close,
}: {
  title: string
  children: ReactNode
  close: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <div className="dialog-inner">
        <header>
          <h2>{title}</h2>
          <button className="icon-button" onClick={close} title="关闭">
            <X size={19} />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  )
}

type ModelProps = {
  settings: Settings
  save: (s: Settings) => void
  close: () => void
  providers: Provider[]
}
export function Models({ settings, save, close, providers }: ModelProps) {
  const [s, set] = useState(settings)
  useEffect(() => {
    document.documentElement.dataset.theme = s.provider
    return () => {
      document.documentElement.dataset.theme = settings.provider
    }
  }, [s.provider, settings.provider])
  const [reveal, toggle] = useState(false)
  const p = providers.find((p) => p.id === s.provider)
  const oldId = s.provider === 'deepseek' && s.model.trim().toLowerCase() === 'deepseek-v4pro'
  const invalid = oldId || (s.enabled && !ready(s, p))
  const manual = s.model.trim() !== p?.model
  return (
    <Modal title="模型设置" close={close}>
      <form
        className="models-form"
        onSubmit={(e) => {
          e.preventDefault()
          if (invalid) return
          save({ ...s, key: s.key.trim(), model: s.model.trim() })
        }}
      >
        <label className="toggle-row">
          <span>导入时启用 AI 解读</span>
          <input
            type="checkbox"
            checked={s.enabled}
            onChange={(e) => set({ ...s, enabled: e.target.checked })}
          />
        </label>
        <p>导入时只生成依赖图和结论摘录。点结论后，再由同一个模型解释直观含义和作用。</p>
        <label>
          模型服务
          <select
            name="provider"
            aria-label="模型服务"
            value={s.provider}
            onChange={(e) => {
              const next = providers.find((p) => p.id === e.target.value)!
              toggle(false)
              set({
                ...s,
                provider: next.id,
                model: next.model,
                effort: next.defaultEffort,
                key: '',
              })
            }}
          >
            {providers.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <small>{p?.url}</small>
        <label>
          模型名称
          <input
            name="model"
            value={s.model}
            placeholder={p?.model}
            maxLength={180}
            onChange={(e) =>
              set({
                ...s,
                model: e.target.value,
                effort: e.target.value.trim() === p?.model ? p.defaultEffort : 'default',
              })
            }
          />
        </label>
        <small>
          {manual
            ? '自填模型默认由服务决定思考强度。若选择其他档位，请确认模型支持相应参数。'
            : p?.tip}
        </small>
        <label>
          API Key
          <span className="key-field">
            <input
              type={reveal ? 'text' : 'password'}
              autoComplete="off"
              value={s.key}
              onChange={(e) => set({ ...s, key: e.target.value })}
              placeholder={!p?.keyRequired ? '可留空' : '输入密钥'}
            />
            <button
              type="button"
              title={reveal ? '隐藏' : '显示'}
              className="icon-button"
              onClick={() => toggle(!reveal)}
            >
              {reveal ? <EyeOff size={17} /> : <Eye size={17} />}
            </button>
          </span>
        </label>
        <small>
          密钥只在当前页面有效，切换服务会清空。
          {s.key.trim() && !/^[!-~]+$/.test(s.key.trim()) && (
            <b className="key-error">请检查密钥中是否包含空格或中文字符。</b>
          )}
        </small>
        <div className="model-fields">
          <label>
            思考强度
            <select
              name="effort"
              aria-label="思考强度"
              value={s.effort}
              disabled={!p || p.efforts.length < 2}
              onChange={(e) => set({ ...s, effort: e.target.value as Settings['effort'] })}
            >
              {p?.efforts.map((e) => (
                <option key={e.value} value={e.value}>
                  {e.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            单次超时
            <select
              name="timeout"
              aria-label="单次超时"
              value={s.timeout}
              onChange={(e) => set({ ...s, timeout: Number(e.target.value) })}
            >
              {[180, 300, 600, 1200, 1800].map((n) => (
                <option key={n} value={n}>
                  {n / 60} 分钟
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="billing-note">
          {s.effort === 'max' ? '最高档会使用更多推理额度。' : ''}
          导入、首次点开结论和发送问题可能计费。命中缓存时不再调用模型。框选问答需要模型支持图片。
        </div>
        {invalid && (
          <small className="key-error" role="alert">
            {oldId ? '模型名称应为 deepseek-v4-pro。' : '请填写模型名称和该服务需要的有效密钥。'}
          </small>
        )}
        <footer>
          <button type="button" className="secondary" onClick={close}>
            取消
          </button>
          <button disabled={invalid} className="primary">
            <Check size={16} />
            保存设置
          </button>
        </footer>
      </form>
    </Modal>
  )
}

type UploadProps = {
  reference?: Citation
  settings: Settings
  providers: Provider[]
  close: () => void
  config: () => void
  initialArchive: boolean
  resume: (a: Archive) => void
  done: (paper: Paper, file: File, enable: boolean) => void
  others: Paper[]
  link: (id: string) => void
}
export function Uploader({
  resume,
  initialArchive,
  reference,
  settings,
  providers,
  close,
  config,
  done,
  others,
  link,
}: UploadProps) {
  const input = useRef<HTMLInputElement>(null)
  const controller = useRef<AbortController | null>(null)
  const [file, setFile] = useState<File>()
  const [error, report] = useState('')
  const [recover, offer] = useState(false)
  const [step, progress] = useState<ReadingStep>({ stage: 'extract' })
  const [over, drag] = useState(false)
  const [busy, setBusy] = useState(false)
  const [enable, setEnable] = useState(settings.enabled)
  const [archive, setArchive] = useState(initialArchive)
  const [maps, setMaps] = useState<MapEntry[]>([])
  const matching = maps.find((m) => sameProfile(m.profile, settings))
  useEffect(() => {
    let stale = false
    if (file && !archive)
      void mapsFor(file)
        .then((result) => {
          if (!stale) setMaps(result)
        })
        .catch(() => {})
    return () => {
      stale = true
    }
  }, [file, archive])
  const provider = providers.find((p) => p.id === settings.provider)
  useEffect(() => setEnable(settings.enabled), [settings.enabled])
  useEffect(() => () => controller.current?.abort(), [])
  function select(next?: File) {
    if (!next) return
    const restoreFile = /\.mathatom$/i.test(next.name)
    const err = restoreFile
      ? next.size > 128 * 1024 * 1024
        ? '结果文件超过 128 MB。'
        : ''
      : !/\.(pdf|tex)$/i.test(next.name)
        ? '请选择 PDF、TeX 或 .mathatom 结果文件。'
        : next.size > 12 * 1024 * 1024
          ? '请选择 12 MB 以内的论文。'
          : ''
    if (!err) setArchive(restoreFile)
    if (input.current) input.current.value = ''
    offer(false)
    report(err)
    setMaps([])
    setFile(err ? undefined : next)
  }
  async function upload(offline?: MapEntry) {
    if (!file || busy) return
    const current = new AbortController()
    controller.current = current
    setBusy(true)
    progress({ stage: 'extract' })
    report('')
    offer(false)
    const ai = !!offline || enable
    try {
      if (archive) {
        const loaded = await loadArchive(file, current.signal)
        current.signal.throwIfAborted()
        resume(loaded)
        return
      }
      const cached =
        offline ||
        (enable
          ? (await mapsFor(file).catch(() => [])).find((m) => sameProfile(m.profile, settings))
          : undefined)
      current.signal.throwIfAborted()
      if (enable && !cached && !ready(settings, provider)) {
        report('请先点击模型名称，配置模型和 API Key。')
        return
      }
      let paper: Paper
      if (cached) {
        progress({ stage: 'cache' })
        paper = await restore(file, cached, current.signal).catch(() => {
          throw new ImportFailure('无法用原文重建缓存，未调用模型。可从论文菜单清理缓存再导入。')
        })
        if (offline) paper.offlineProfile = profile(cached.profile)
      } else {
        paper = await readArticle(file, enable ? settings : undefined, current.signal, progress)
        paper.fingerprint = await fingerprint(file)
        if (enable) paper.plannedWith = planKey(settings)
      }
      current.signal.throwIfAborted()
      paper.autoDetail = enable && !offline
      if (ai) {
        const count = paper.nodes.filter((n) => n.modelFields?.includes('summary')).length
        const complete = count === paper.nodes.length
        if (!cached && complete && !(await rememberMap(paper, settings)))
          paper.warnings = [
            ...(paper.warnings || []),
            '浏览器无法保存这篇论文的缓存，本次结果仅在当前页面可用。',
          ]
        current.signal.throwIfAborted()
        await fillDetails(paper, cached?.profile || settings).catch(() => {})
      }
      current.signal.throwIfAborted()
      done(paper, file, ai)
    } catch (e) {
      if (current.signal.aborted) return
      offer(e instanceof ImportFailure && e.recoverable)
      report(
        e instanceof ImportFailure || e instanceof ArchiveError
          ? e.message
          : archive
            ? '结果文件无法读取，请检查文件是否完整。'
            : '连接中断，请检查服务状态后重试。',
      )
    } finally {
      if (controller.current === current) {
        setBusy(false)
        controller.current = null
      }
    }
  }
  function stop() {
    controller.current?.abort()
    controller.current = null
    setBusy(false)
    report('已停止，文件仍已选中。已经发出的模型请求可能计费。')
  }
  if (busy && enable && file && !archive)
    return (
      <Modal title="正在分析文章" close={stop}>
        <FirstRead file={file} step={step} provider={provider} settings={settings} stop={stop} />
      </Modal>
    )
  return (
    <Modal title={reference ? '关联外部文献' : '导入论文'} close={close}>
      <div className="import-options" role="group" aria-label="选择文件类型">
        {['新论文', '导入结果'].map((title, i) => (
          <button
            type="button"
            key={title}
            disabled={busy}
            aria-pressed={archive === !!i}
            onClick={() => {
              if (archive === !!i) return
              setFile(undefined)
              setArchive(!!i)
              setMaps([])
              report('')
              offer(false)
            }}
          >
            {title}
          </button>
        ))}
      </div>
      {reference && (
        <div className="ref-info">
          <BookOpen size={17} />
          <div>
            <b>
              {reference.label} {reference.title}
            </b>
            <p>
              {reference.authors} {reference.year}
            </p>
            请确认上传的文件与引用相符。
          </div>
        </div>
      )}
      <input
        type="file"
        hidden
        accept={archive ? '.mathatom' : '.tex,.pdf,.mathatom'}
        ref={input}
        onChange={(e) => select(e.target.files?.[0])}
      />
      <button
        disabled={busy}
        className={'dropzone ' + (over ? 'over' : '')}
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          drag(true)
        }}
        onDragLeave={() => drag(false)}
        onDrop={(e) => {
          e.preventDefault()
          drag(false)
          if (!busy) select(e.dataTransfer.files[0])
        }}
      >
        {busy ? (
          <Loader2 size={28} className="spin" />
        ) : file ? (
          <FileText size={28} />
        ) : (
          <CloudUpload size={32} />
        )}
        <strong>
          {busy
            ? archive
              ? '正在校验结果…'
              : '正在提取依赖…'
            : file?.name || (archive ? '选择或拖入结果文件' : '点击选择或拖入论文')}
        </strong>
        <span>
          {busy && enable && !archive
            ? '正在识别结论，随后分析文章结构'
            : file
              ? (file.size < 1024
                  ? file.size + ' B'
                  : file.size < 1024 * 1024
                    ? (file.size / 1024).toFixed(1) + ' KB'
                    : (file.size / 1024 / 1024).toFixed(2) + ' MB') + ' · 点击更换文件'
              : archive
                ? 'Math Atom · .mathatom'
                : 'PDF 或单个 TeX 文件，最大 12 MB'}
        </span>
      </button>
      {archive ? (
        <p className="archive-note">
          直接恢复原文、依赖图和已保存的解读。打开文件无需 API
          Key，不会调用模型。请只打开来源可信的文件。
        </p>
      ) : (
        <>
          <p>PDF 需要文字层。没有定理编号时，可由 AI 从正文查找结论。</p>
          <div className="upload-option">
            <label className="check">
              <input
                disabled={busy}
                type="checkbox"
                checked={enable}
                onChange={(e) => {
                  setEnable(e.target.checked)
                  offer(false)
                  report('')
                }}
              />
              AI 解读
            </label>
            <button disabled={busy} className="text-button" onClick={config}>
              {settings.model}
              <Settings2 size={15} />
            </button>
          </div>
          {file && !!maps.length && (
            <div className="restore-row">
              {enable && matching ? (
                <span>已找到相同设置的本地缓存，导入不消耗 token。</span>
              ) : (
                <button type="button" disabled={busy} onClick={() => upload(maps[0])}>
                  打开本地缓存 · {maps[0].profile.model}
                </button>
              )}
            </div>
          )}
          <small>
            {enable
              ? '先生成拓扑图和结论摘录。未命中缓存时，会将论文片段发送给 ' +
                provider?.name +
                '。点开未解读的结论会另行调用模型。'
              : '由本机解析，点击节点不自动调用 AI。'}
            {enable && ' 结构、引用片段与解读保存在此浏览器，可在论文菜单中清理。'}
          </small>
        </>
      )}
      {reference && !busy && others.length > 0 && (
        <label>
          或关联当前会话中的论文
          <select value="" onChange={(e) => link(e.target.value)}>
            <option disabled value="">
              选择已导入的论文
            </option>
            {others.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
      )}
      {recover ? (
        <div role="status" className="recovery">
          {error}
          <button
            className="text-button"
            onClick={() => {
              setEnable(true)
              offer(false)
              report('')
              if (!ready(settings, provider) || provider?.id === 'local') config()
            }}
          >
            使用 AI 查找结论 <ArrowRight size={14} />
          </button>
        </div>
      ) : (
        error && (
          <div className="error" role="alert">
            {error}
          </div>
        )
      )}
      <footer>
        {!reference && !archive && (
          <a href="/api/example/source" download className="text-button">
            <Download size={15} />
            示例 TeX
          </a>
        )}
        <div className="grow" />
        <button className="secondary" onClick={close}>
          取消
        </button>
        <button disabled={busy || !file} className="primary" onClick={() => upload()}>
          {archive
            ? reference
              ? '打开并关联'
              : '打开结果'
            : reference
              ? '解析并关联'
              : enable && matching
                ? '从缓存打开'
                : 'Go Atom'}
          <ArrowRight size={16} />
        </button>
      </footer>
    </Modal>
  )
}

export function Help({ close }: { close: () => void }) {
  return (
    <Modal title="阅读指南" close={close}>
      <div className="guidance">
        <h3>从主定理向下阅读</h3>
        <p>
          沿箭头找到当前结论用到的前提。点节点看完整表述，点编号查假设与前提，点“方法”看证明。默认展示全文，未连入主图的结论单独列出。也可只看主定理的依赖。
        </p>
        <h3>跟踪一行推导</h3>
        <p>
          输入 (14)
          这样的编号可搜索公式。点击原文或回答中可跳转的公式编号核查依据，再用阅读区左上方的返回按钮接着读。
        </p>
        <h3>核对 PDF 原文</h3>
        <p>
          点击原页中标紫的引用或证明上方的公式编号，可跳转到对应结论或证明。段落显示不完整时可切换到整页。AI
          读取文字层，复杂公式请核对原页。
        </p>
        <h3>进入引用的文献</h3>
        <p>
          虚线只表示作为前提的外部结果。点击文献并关联文件后，连线变绿，再点击文献即可查看它的依赖图。
        </p>
        <h3>跟踪 AI 解读</h3>
        <p>
          勾选 AI
          解读后仅生成拓扑图和结论摘录。点图上的结论或「结论」标签会按需获取直观理解和作用。查看依赖关系、证明和公式不触发解读。
        </p>
        <h3>划选原文提问</h3>
        <p>
          在阅读区拖选文字或公式，右键点「问
          AI」，也可以直接点选区旁的按钮。核对选段，写下问题或留空，点击「发送」。PDF
          公式可能需要手动校正。回答显示在「问答」里，可随结果文件一起保存。
        </p>
        <h3>框选 PDF</h3>
        <p>在 PDF 原页框选公式，核对截图后发给支持图片的模型。模型会先转写，再解答。</p>
        <h3>保存与继续阅读</h3>
        <p>
          浅绿色节点表示已完成解读。点「保存结果」可下载包含原文的 .mathatom
          文件，日后在「导入论文」中选择「导入结果」。浏览器也会自动缓存完整解读，可从论文菜单管理。
        </p>
        <h3>阅读整篇原文</h3>
        <p>
          点顶部「原文」可浏览 PDF 或 TeX 源码，在原文中框选后提问。TeX
          框选发送文字。点击「返回依赖图」继续阅读。
        </p>
        <h3>移动画布</h3>
        <p>
          拖动空白处平移，滚轮上下浏览长图，按住 Ctrl 或 ⌘ 滚动或用左下角按钮缩放。按 /
          搜索。切换论文和下载示例可用顶部的论文菜单。
        </p>
      </div>
      <footer>
        <button className="primary" onClick={close}>
          开始阅读
          <ChevronRight size={15} />
        </button>
      </footer>
    </Modal>
  )
}
