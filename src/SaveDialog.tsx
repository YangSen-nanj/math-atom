import { useState } from 'react'
import { Download, FileBox, LoaderCircle } from 'lucide-react'
import { ArchiveError, relatedPapers, saveArchive, type Position } from './archive'
import type { SavedQuestion } from './Ask'
import { Modal } from './Dialogs'
import type { Extra } from './TexSettings'
import { sampleId, type Paper } from './types'

export function SaveDialog({
  paper,
  papers,
  files,
  position,
  history,
  extra,
  apiKey,
  close,
  notify,
}: {
  paper: Paper
  papers: Paper[]
  files: Map<string, File>
  position: Position
  history: (p: Paper) => SavedQuestion[]
  extra: Record<string, Extra>
  apiKey: string
  close: () => void
  notify: (s: string) => void
}) {
  const [include, setInclude] = useState(true)
  const [linked, setLinked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, report] = useState('')
  const related = relatedPapers(paper, papers)
  const selection = linked ? related : [paper]
  const logs = selection.map((p) => history(p))
  const count = logs.flat().length
  const read = paper.nodes.filter((n) => n.modelAnnotated && n.meaning && n.role).length
  async function save() {
    if (busy) return
    setBusy(true)
    report('')
    try {
      const documents = await Promise.all(
        selection.map(async (p, i) => {
          let file = files.get(p.id)
          if (!file && p.id === sampleId) {
            const response = await fetch('/api/example/source')
            if (response.ok)
              file = new File([await response.blob()], 'gradient-descent.tex', {
                type: 'text/plain',
              })
          }
          if (!file) throw new ArchiveError('找不到原始文件，请重新导入论文。')
          return { paper: p, file, extra: extra[p.id], questions: include ? logs[i] : [] }
        }),
      )
      await saveArchive({ documents, position }, apiKey)
      notify('已开始下载，可在「导入论文」中重新打开结果。')
      close()
    } catch (e) {
      report(e instanceof ArchiveError ? e.message : '保存失败，请检查文件或尝试只保存本文。')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      title="保存结果"
      close={() => {
        if (!busy) close()
      }}
    >
      <div className="save-panel">
        <div className="save-summary">
          <FileBox size={24} />
          <div>
            <strong>{paper.title}</strong>
            <small>
              {paper.nodes.length} 个节点 ·{' '}
              {paper.id === sampleId || paper.example ? '内置示例' : '已解读 ' + read + ' 个'} ·
              .mathatom
            </small>
          </div>
        </div>
        <p>
          将原文、依赖图、结论摘录、已有解读和阅读位置保存到一个文件。下次选择「导入结果」即可继续阅读。
        </p>
        {related.length > 1 && (
          <label>
            <input
              type="checkbox"
              checked={linked}
              disabled={busy}
              onChange={(e) => setLinked(e.target.checked)}
            />
            包含关联文献原文与解读（{related.length - 1} 篇）
          </label>
        )}
        {count > 0 && (
          <label>
            <input
              type="checkbox"
              checked={include}
              disabled={busy}
              onChange={(e) => setInclude(e.target.checked)}
            />
            包含已完成的问答记录及框选截图（{count} 条）
          </label>
        )}
        <small>
          文件未加密，不保存 API
          Key。分享前请确认有权分享原文，并检查问答中的私人信息。未完成的请求不会写入。
        </small>
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        <footer>
          <button className="secondary" disabled={busy} onClick={close}>
            取消
          </button>
          <button className="primary" onClick={save} disabled={busy}>
            {busy ? <LoaderCircle className="spin" size={16} /> : <Download size={16} />}保存到本地
          </button>
        </footer>
      </div>
    </Modal>
  )
}
