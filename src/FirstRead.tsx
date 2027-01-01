import { useEffect, useState } from 'react'
import { Check, FileText, Loader2, Square } from 'lucide-react'
import type { Provider, Settings } from './types'
import type { ReadingStep } from './read'
import './firstread.css'

export function FirstRead({
  file,
  step,
  provider,
  settings,
  stop,
}: {
  file: File
  step: ReadingStep
  provider?: Provider
  settings: Settings
  stop: () => void
}) {
  const [start] = useState(Date.now)
  const [seconds, setTime] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(
      () => setTime(Math.max(0, Math.floor((Date.now() - start) / 1000))),
      1000,
    )
    return () => clearInterval(timer)
  }, [start])
  const stage = ['extract', 'cache'].includes(step.stage) ? 0 : ['verify', 'summaries'].includes(step.stage) ? 2 : 1
  const label = ['读取正文与公式', '核对定理和依赖', '整理各节点的结论摘录']
  const name = provider?.name.split(/ ·| 官方/)[0] || settings.model
  const effort = provider?.efforts.find((e) => e.value === settings.effort)?.label
  const current =
    (step.detail || label[stage]) +
    ((step.batches || 0) > 1 ? ' · ' + step.batch + ' / ' + step.batches : '')
  return (
    <div className="first-read">
      <div className="reading-sign">
        <img alt="" src="/atom.svg" />
      </div>
      <h2>{step.stage === 'cache' ? '正在读取本地缓存' : step.stage === 'extract' ? '正在读取原文' : '正在用 ' + name + ' 分析文章'}</h2>
      <div className="reading-meta">
        <strong>{settings.model}</strong>
        {effort && (
          <span>
            {effort === '模型默认' || effort === '关闭思考' ? effort : '思考强度 · ' + effort}
          </span>
        )}
      </div>
      <div className="reading-sheet">
        <div className="reading-file">
          <FileText size={16} />
          <span className="ellipsis" title={file.name}>
            {file.name}
          </span>
          <time>
            {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}
          </time>
        </div>
        <div
          role="progressbar"
          className="track indeterminate"
          aria-label="文章分析进度"
          aria-valuetext={current}
        />
        <ol aria-live="polite">
          {label.map((text, i) => (
            <li key={text} className={i === stage ? 'current' : i < stage ? 'checked' : ''}>
              {i < stage ? (
                <Check size={16} />
              ) : i === stage ? (
                <Loader2 size={16} className="spin" />
              ) : (
                <i />
              )}
              {i === stage ? current : text}
            </li>
          ))}
        </ol>
      </div>
      <p>
        {step.stage === 'cache' ? '正在用原文核对缓存。不会调用模型。' : seconds < 120
          ? '分析可能需要 1–2 分钟或更久。'
          : '模型仍在处理，长篇或复杂证明可能需要更多时间。'}
        <br />
        出图后，点击节点可查看直观理解和作用。
      </p>
      <button className="secondary" onClick={stop}>
        <Square size={11} fill="currentColor" />
        停止分析
      </button>
    </div>
  )
}
