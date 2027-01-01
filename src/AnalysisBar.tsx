import { useState, useEffect } from 'react'
import { BrainCircuit, Square } from 'lucide-react'
import { type Job, describeStep } from './useAnalysis'
import type { Provider } from './types'
import './analysis.css'

export function AnalysisBar({
  job,
  provider,
  stop,
}: {
  job: Job
  provider?: Provider
  stop: () => void
}) {
  const [now, tick] = useState(Date.now)
  useEffect(() => {
    const id = window.setInterval(() => tick(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])
  const seconds = Math.max(0, Math.floor((now - job.started) / 1000))
  const clock = Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0')
  const effort = provider?.efforts.find((e) => e.value === job.effort)?.label
  const known = job.total > 0 && job.stage === 'complete'
  const description = describeStep(job)
  return (
    <section className="analysis-bar" aria-label="AI 解读进度">
      <div className="analysis-meta">
        <BrainCircuit size={20} />
        <strong className="ellipsis" title={provider?.name + ' · ' + job.model}>
          {job.model}
        </strong>
        <span className="effort-chip">
          {effort === '关闭思考'
            ? '快速回答'
            : effort === '模型默认'
              ? '模型默认'
              : '思考 · ' + effort}
        </span>
      </div>
      <div className="analysis-work">
        <div className="phase">
          <span role="status" title={description} className="ellipsis">
            {description}
          </span>
          <span className="times" title={'累计用时。进度按已处理的节点计数。'}>
            {known && (
              <b>
                {job.completed} / {job.total} 节点
              </b>
            )}
            <time>{clock}</time>
          </span>
        </div>
        <div
          className={'track' + (!known ? ' indeterminate' : '')}
          role="progressbar"
          aria-label="解读进度"
          aria-valuetext={
            known
              ? description + '，已处理 ' + job.completed + ' / ' + job.total + ' 个节点'
              : description
          }
          aria-valuemin={0}
          aria-valuemax={known ? job.total : undefined}
          aria-valuenow={known ? job.completed : undefined}
        >
          {known && <i style={{ width: (100 * job.completed) / job.total + '%' }} />}
        </div>
      </div>
      <button onClick={stop} className="cancel-job" title="停止后保留已生成的讲解">
        <Square fill="currentColor" size={10} />
        停止
      </button>
    </section>
  )
}
