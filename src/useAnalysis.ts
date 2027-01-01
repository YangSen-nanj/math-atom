import { settingsHeaders, records } from './read'
import { findDetail, planOf, profile, rememberDetail, sameProfile } from './localCache'
import { useRef, useState, type Dispatch, type SetStateAction } from 'react'
import type { Paper, Result, Settings } from './types'

type Step = {
  stage: 'waiting' | 'structure' | 'overview' | 'retry' | 'complete'
  completed: number
  total: number
  detail?: string
}
export type Job = Step & {
  started: number
  model: string
  provider: string
  effort: Settings['effort']
  paperId: string
  nodeId: string
  label: string
}
type Event = {
  progress?: Step
  node?: Pick<Result, 'id' | 'meaning' | 'role' | 'modelFields'>
  error?: string
  done?: boolean
  warnings?: string[]
}
export function describeStep(job: Job) {
  return job.label + ' · ' + (job.detail || '正在解读直观理解与作用')
}

export function useAnalysis(
  setPapers: Dispatch<SetStateAction<Paper[]>>,
  notify: (text: string) => void,
) {
  const [jobs, setJobs] = useState<Record<string, Job>>({})
  const controllers = useRef(new Map<string, AbortController>())
  const originals = useRef(new Map<string, File>())

  // Deduplicate before the asynchronous cache lookup. Completion always patches
  // the originating paper/node, even when the reader has moved elsewhere.
  async function start(
    paper: Paper,
    config: Settings,
    node: Result,
    mode: 'auto' | 'manual' | 'refresh' | 'offline' = 'auto',
    onMiss?: () => void,
  ) {
    const id = paper.id
    const file = originals.current.get(id)
    const k = id + ':' + node.id
    if (!file || controllers.current.has(k)) return
    const controller = new AbortController()
    controllers.current.set(k, controller)
    const { signal } = controller
    const offline =
      node.modelAnnotated && node.model && node.provider && node.effort
        ? { model: node.model, provider: node.provider, effort: node.effort }
        : paper.offlineProfile
    const s = mode === 'offline' && offline ? { ...config, ...profile(offline), key: '' } : config
    const prior = paper.structure?.source === 'model' ? planOf(paper.structure) : undefined
    function patch(fields: Partial<Result>) {
      setPapers((all) =>
        all.map((p) =>
          p.id !== id
            ? p
            : {
                ...p,
                nodes: p.nodes.map((n) => (n.id !== node.id ? n : { ...n, ...fields })),
              },
        ),
      )
    }
    const apply = (meaning: string, role: string, cached: boolean, error?: string) => {
      const fields: string[] = (node.modelFields || []).filter((x) => x === 'summary')
      if (meaning) fields.push('meaning')
      if (role) fields.push('role')
      patch({
        meaning,
        role,
        modelFields: fields,
        modelAnnotated: true,
        ...profile(s),
        detailCached: cached,
        detailError: error,
      })
    }
    let issue = ''
    try {
      const previous =
        node.modelAnnotated &&
        node.meaning &&
        node.role &&
        node.model &&
        node.provider &&
        node.effort &&
        sameProfile({ model: node.model, provider: node.provider, effort: node.effort }, s)
      if (mode !== 'refresh') {
        const saved = previous ? node : await findDetail(paper, node, s)
        signal.throwIfAborted()
        if (saved) {
          apply(saved.meaning, saved.role, true)
          return
        }
      }
      if (mode === 'offline') {
        if (onMiss) onMiss()
        else if (!node.modelAnnotated) notify('此节点还没有缓存，可手动选择模型解读。')
        return
      }
      if (paper.requestEstimates?.[node.id] === 0) {
        patch({ detailError: '当前节点缺少可读文字，请核对原文或导入 TeX。' })
        return
      }
      const info: Job = {
        ...profile(s),
        paperId: id,
        nodeId: node.id,
        label: node.label,
        started: Date.now(),
        stage: 'waiting',
        completed: 0,
        total: 1,
      }
      setJobs((all) => ({ ...all, [k]: info }))
      patch({ detailError: undefined })
      const context =
        paper.sourceMap || prior
          ? new Blob([JSON.stringify({ ...paper.sourceMap, plan: prior })])
          : undefined
      const response = await fetch('/api/parse', {
        method: 'POST',
        body: context ? new Blob([context, file]) : file,
        signal,
        headers: {
          ...settingsHeaders(file, s),
          'X-Atom-Node': node.id,
          ...(context ? { 'X-Atom-Context': String(context.size) } : {}),
        },
      })
      if (!response.ok || !response.body) {
        const failure = await response.json().catch(() => ({}))
        issue =
          typeof failure.detail === 'string' ? failure.detail : '解读未能启动，请检查模型设置。'
        return
      }
      let result: Event['node']
      for await (const event of records<Event>(response.body)) {
        signal.throwIfAborted()
        if (event.error) {
          issue = event.error
          return
        }
        if (event.progress) {
          const { stage, completed, total, detail } = event.progress
          setJobs((all) => ({ ...all, [k]: { ...info, stage, completed, total, detail } }))
        }
        if (event.node?.id === node.id) result = event.node
        if (!event.done) continue
        const meaning = result?.modelFields?.includes('meaning') ? result.meaning?.trim() || '' : ''
        const role = result?.modelFields?.includes('role') ? result.role?.trim() || '' : ''
        if (!meaning || !role) {
          issue = event.warnings?.[0] || '解读未返回完整内容，可稍后重试。'
          if ((meaning || role) && !previous) {
            apply(meaning, role, false, issue)
          }
          return
        }
        if (!(await rememberDetail(paper, node, s, meaning, role).catch(() => false)))
          notify('浏览器未能保存缓存，本次解读仅在当前页面可用。')
        apply(meaning, role, false)
        return
      }
      issue = '连接中断，未收到完整的解读。'
    } catch {
      issue = signal.aborted ? '本次解读已停止，可随时重试。' : '模型连接中断，请重试。'
    } finally {
      if (issue) patch({ detailError: issue })
      controllers.current.delete(k)
      setJobs((all) => {
        if (!all[k]) return all
        const copy = { ...all }
        delete copy[k]
        return copy
      })
    }
  }
  return {
    start,
    jobs,
    originals,
    stop: (job: Job) => controllers.current.get(job.paperId + ':' + job.nodeId)?.abort(),
  }
}
