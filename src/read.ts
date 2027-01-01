import type { Paper, Settings } from './types'

export type ReadingStep = {
  stage:
    | 'cache'
    | 'summaries'
    | 'extract'
    | 'waiting'
    | 'discovery'
    | 'structure'
    | 'review'
    | 'verify'
    | 'retry'
  detail?: string
  batch?: number
  batches?: number
}

export class ImportFailure extends Error {
  constructor(
    message: string,
    readonly recoverable = false,
  ) {
    super(message)
  }
}

export function settingsHeaders(file: File, s: Settings) {
  return {
    'X-Atom-Filename': encodeURIComponent(file.name),
    'X-Atom-Stream': '1',
    ...modelHeaders(s),
  }
}

export function modelHeaders(s: Settings) {
  return {
    'X-Atom-Workflow': 'focus',
    'X-Atom-Provider': s.provider,
    'X-Atom-Model': encodeURIComponent(s.model),
    'X-Atom-Key': s.key.trim(),
    'X-Atom-Effort': s.effort,
    'X-Atom-Timeout': String(s.timeout),
  }
}

// Reads whole records even when a chunk splits a UTF-8 character. Empty lines
// are server keepalives and say nothing about the amount of work completed.
export async function* records<T>(body: ReadableStream<Uint8Array<ArrayBuffer>>) {
  const input = body.pipeThrough(new TextDecoderStream()).getReader()
  let rest = ''
  try {
    while (true) {
      const { value, done } = await input.read()
      const lines = (rest + (value || '')).split('\n')
      rest = lines.pop()!
      for (const row of lines) if (row.trim()) yield JSON.parse(row) as T
      if (done) {
        if (rest.trim()) yield JSON.parse(rest) as T
        return
      }
    }
  } finally {
    input.releaseLock()
  }
}

type Update = {
  progress?: ReadingStep
  done?: boolean
  paper?: Paper
  error?: string
}
export async function readArticle(
  file: File,
  settings: Settings | undefined,
  signal: AbortSignal,
  progress: (step: ReadingStep) => void,
): Promise<Paper> {
  const response = await fetch('/api/parse', {
    method: 'POST',
    body: file,
    signal,
    headers: settings
      ? { ...settingsHeaders(file, settings), 'X-Atom-Prepare': '1' }
      : { 'X-Atom-Filename': encodeURIComponent(file.name), 'X-Atom-Workflow': 'focus' },
  })
  if (!response.ok || !response.body) {
    const data = await response.json().catch(() => ({}))
    throw new ImportFailure(
      data.detail || '读取失败，请检查文件或服务器。',
      response.headers.get('X-Atom-Recoverable') === '1',
    )
  }
  if (!settings) return response.json()
  for await (const row of records<Update>(response.body)) {
    signal.throwIfAborted()
    if (row.progress) progress(row.progress)
    if (row.error) throw new ImportFailure(row.error)
    if (
      row.done &&
      row.paper?.structure?.source === 'model' &&
      row.paper.nodes.some((n) => n.id === row.paper!.mainId)
    )
      return row.paper
  }
  throw new ImportFailure('分析在完成前中断，未生成依赖图。可以保留当前文件重试。')
}
