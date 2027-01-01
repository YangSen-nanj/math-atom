import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertCircle, Check, FileText, LoaderCircle } from 'lucide-react'
import { Modal } from './Dialogs'
import { Formula, type MacroTable } from './Math'
import type { Paper } from './types'
import './tex.css'

export type Extra = { text: string; definitions: MacroTable }

// Supplemental definitions are local view preferences. They never change
// source files, saved annotations.
export function usePaperTex(paper: Paper) {
  const [manual, store] = useState<Record<string, Extra>>({})
  const extra = manual[paper.id]
  const [unresolved, setUnresolved] = useState<{ table: MacroTable; names: string[] }>()
  const context = useMemo(() => {
    if (!paper.texMacros) return {}
    const macros = { ...paper.texMacros, ...extra?.definitions }
    return {
      macros,
      report: (names: string[]) =>
        setUnresolved((prev) => {
          const old = prev?.table === macros ? prev.names : []
          if (old.length >= 64 || names.every((n) => old.includes(n))) return prev
          return { table: macros, names: Array.from(new Set([...old, ...names])).slice(0, 64) }
        }),
    }
  }, [paper.id, paper.texMacros, extra])
  const missing = unresolved && unresolved.table === context.macros ? unresolved.names : []
  function save(value: Extra, id = paper.id) {
    store((prev) => ({ ...prev, [id]: value }))
  }
  return { context, missing, extra, save, manual }
}

export function TexSettings({
  original,
  extra,
  missing,
  onSave,
  close,
}: {
  original: MacroTable
  extra?: Extra
  missing: string[]
  onSave: (extra: Extra) => void
  close: () => void
}) {
  const [text, edit] = useState(extra?.text || '')
  const [busy, setBusy] = useState(false)
  const [error, fail] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const request = useRef<AbortController | undefined>(undefined)
  useEffect(() => () => request.current?.abort(), [])
  const vectors = missing.filter((k) => /^\\bm[A-Za-z]$/.test(k))
  const definitions = Object.entries(original)
  function change(s: string) {
    edit(s)
    fail('')
  }
  async function load(file: File) {
    if (file.size > 128 * 1024) {
      fail('文件超过 128 KB，请只粘贴所需的数学宏。')
      return
    }
    setBusy(true)
    try {
      const value = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
      change([text, value].filter(Boolean).join('\n'))
    } catch {
      fail('无法读取文件，请直接粘贴定义或使用 UTF-8 文本。')
    } finally {
      setBusy(false)
    }
  }
  async function apply() {
    if (busy) return
    if (!text.trim()) {
      onSave({ text: '', definitions: {} })
      return
    }
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    fail('')
    try {
      const response = await fetch('/api/tex-macros', {
        method: 'POST',
        cache: 'no-store',
        signal: controller.signal,
        headers: { 'X-Atom-Tex-Macros': '1' },
        body: text,
      })
      const data = await response.json()
      if (!response.ok) {
        fail(data.detail || '未能读取宏定义。')
        return
      }
      if (!controller.signal.aborted) onSave({ text, definitions: data.texMacros })
    } catch {
      if (!controller.signal.aborted) fail('无法读取宏定义，请检查本地服务。')
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }
  return (
    <Modal title="TeX 公式设置" close={close}>
      <div className="tex-settings">
        {definitions.length ? (
          <details>
            <summary>已从原文读取 {definitions.length} 个数学宏</summary>
            <div>
              {definitions.map(([k, v]) => (
                <div key={k}>
                  <code>{k}</code>
                  <code>{v}</code>
                </div>
              ))}
            </div>
          </details>
        ) : (
          <p>当前论文没有可直接读取的数学宏。</p>
        )}
        {!!missing.length && (
          <div className="tex-missing">
            <b>以下命令暂时保留原名</b>
            <div>
              {missing.map((k) => (
                <code key={k}>{k}</code>
              ))}
            </div>
          </div>
        )}
        <div className="tex-label">
          <label htmlFor="tex-extra">补充宏定义</label>
          <input
            type="file"
            hidden
            ref={input}
            accept=".sty,.tex,.txt"
            onChange={(e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (f) void load(f)
            }}
          />
          <button
            className="text-button tex-load"
            onClick={() => input.current?.click()}
            disabled={busy}
          >
            <FileText size={14} />
            载入 .sty 或 .tex
          </button>
        </div>
        <textarea
          id="tex-extra"
          className="tex-input"
          rows={5}
          spellCheck={false}
          value={text}
          onChange={(e) => change(e.target.value)}
          disabled={busy}
          placeholder={
            '粘贴原文中的定义，例如\n\\newcommand{\\bmu}{\\bm{u}}\n\\def\\bmd{\\boldsymbol{d}}'
          }
        />
        {!!vectors.length && (
          <div className="tex-suggestion">
            <div>若原文用这些命令表示粗体向量，可填入示例后核对。</div>
            <div>
              {vectors.slice(0, 6).map((k) => (
                <span key={k}>
                  <code>{k}</code> → <Formula tex={'\\bm{' + k.slice(-1) + '}'} />
                </span>
              ))}
            </div>
            <button
              className="text-button tex-bold"
              disabled={busy}
              onClick={() => {
                change(
                  [
                    text,
                    ...vectors
                      .slice(0, 6)
                      .map((k) => '\\newcommand{' + k + '}{\\bm{' + k.slice(-1) + '}}'),
                  ]
                    .filter(Boolean)
                    .join('\n'),
                )
              }}
            >
              填入粗体示例
            </button>
          </div>
        )}
        <small>
          仅用于本次会话中这篇论文的排版。补充定义优先，清空并应用可恢复原文设置。仅提取支持的数学命令，不执行宏包，也不会发送给模型。
        </small>
        {error && (
          <p className="tex-error" role="alert">
            <AlertCircle size={15} />
            {error}
          </p>
        )}
        <footer>
          {text && (
            <button className="text-button" disabled={busy} onClick={() => change('')}>
              清空补充
            </button>
          )}
          <span className="grow" />
          <button className="secondary" onClick={close}>
            取消
          </button>
          <button className="primary tex-apply" disabled={busy} onClick={apply}>
            {busy ? <LoaderCircle className="spin" size={15} /> : <Check size={16} />}应用到本文
          </button>
        </footer>
      </div>
    </Modal>
  )
}
