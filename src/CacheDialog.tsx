import { useEffect, useState } from 'react'
import { Database, Trash2 } from 'lucide-react'
import { Modal } from './Dialogs'
import { inventory, clearLocal } from './localCache'
import type { Paper } from './types'
import './cache.css'

type Counts = { maps:number; details:number }
export function CacheDialog({paper,close,notify}:{
  paper:Paper; close:()=>void; notify:(s:string)=>void
}) {
  const [counts,set] = useState<Counts[]>()
  const [failed,error] = useState(false)
  const [scope,ask] = useState<undefined|'all'|'paper'>()
  useEffect(()=>{
    const requests = [inventory()]
    if(paper.fingerprint) requests.push(inventory(paper.fingerprint))
    Promise.all(requests).then(set).catch(()=>error(true))
  },[paper.fingerprint])
  async function remove() {
    if (!scope || (scope === 'paper' && !paper.fingerprint)) return
    try {
      await clearLocal(scope === 'paper' ? paper.fingerprint : undefined)
      close()
      notify('已清除所选缓存，本页已打开的结果仍可阅读。')
    } catch { error(true) }
  }
  return (
    <Modal title="本地缓存" close={close}>
      <p>再次选择同一份论文，即可打开已保存的结果。不同模型和思考强度分别保存。</p>
      {failed ? <p className="error">浏览器无法访问缓存。请检查站点数据权限。</p> :
        counts?.map(({maps,details},i)=>
          <div key={i} className="cache-line">
            <Database size={18}/>
            <div><b>{i ? '当前论文' : '此浏览器'}</b>
            <small>{maps} 份依赖图 · {details} 条节点解读</small></div>
            <button className="text-button" disabled={!maps&&!details}
              onClick={()=>ask(i?'paper':'all')}><Trash2 size={14}/>{i?'清除本篇':'清除全部'}</button>
          </div>)}
      <small>仅在此浏览器保存结构、摘录、引用和定位片段、节点解读。不保存原始文件、API Key 或问答。清除站点数据会一并删除缓存。</small>
      {scope && <div className="request-estimate">确认清除{scope==='paper'?'本篇论文的所有模型缓存':'此站点的全部解读缓存'}？当前打开的结果不受影响，清除后无法撤销。</div>}
      <footer>
        {scope && <button className="secondary" onClick={()=>ask(undefined)}>取消</button>}
        <button className="primary" onClick={scope?remove:close}>{scope?'确认清除':'完成'}</button>
      </footer>
    </Modal>
  )
}
