import type { Paper, Profile, Result, Settings, Structure } from './types'

type Plan = Pick<Structure, 'overview' | 'mainIds' | 'secondaryIds'>
type Item = { digest: string; id: string; profile: Profile; saved: number }
export type MapEntry = Item & {
  kind: 'map'
  plan: Plan
  sourceMap?: Paper['sourceMap']
  summaries: { id: string; summary: string }[]
}
type Entry = MapEntry | (Item & { kind: 'detail'; meaning: string; role: string })
const STORE = 'results'
const REV = 'focus-080-v1'
export const profile = ({ provider, model, effort }: Profile): Profile => ({
  provider,
  model,
  effort,
})
export const planKey = (s: Profile) => JSON.stringify([s.provider, s.model, s.effort])
export const sameProfile = (a: Profile, b: Profile) => planKey(a) === planKey(b)
export const planOf = ({ mainIds, secondaryIds, overview }: Structure): Plan => ({
  mainIds,
  secondaryIds,
  overview,
})
let db: Promise<IDBDatabase> | undefined
function openDB() {
  if (!db) {
    db = new Promise<IDBDatabase>((resolve, reject) => {
      const req = indexedDB.open('math-atom-readings', 1)
      req.onupgradeneeded = () => {
        const store = req.result.createObjectStore(STORE, { keyPath: 'id' })
        store.createIndex('paper', 'digest')
      }
      req.onsuccess = () => {
        const conn = req.result
        conn.onversionchange = () => {
          conn.close()
          db = undefined
        }
        resolve(conn)
      }
      req.onblocked = req.onerror = () => reject(new Error('本地缓存不可用'))
    })
  }
  return db
}
async function request<T>(
  access: IDBTransactionMode,
  issue: (store: IDBObjectStore) => IDBRequest<T>,
) {
  const conn = await openDB()
  return new Promise<T>((resolve, reject) => {
    const tx = conn.transaction(STORE, access)
    const req = issue(tx.objectStore(STORE))
    tx.oncomplete = () => resolve(req.result)
    tx.onabort = tx.onerror = () => reject(new Error('浏览器无法读写缓存'))
  })
}

export async function sha(data: ArrayBuffer | string) {
  const hash = await crypto.subtle.digest(
    'SHA-256',
    typeof data === 'string' ? new TextEncoder().encode(data) : data,
  )
  return Array.from(new Uint8Array(hash), (x) => x.toString(16).padStart(2, '0')).join('')
}
const digests = new WeakMap<File, Promise<string>>()
export function fingerprint(file: File) {
  if (!digests.has(file))
    digests.set(
      file,
      file
        .arrayBuffer()
        .then(sha)
        .catch(() => ''),
    )
  return digests.get(file)!
}
const mapId = (digest: string, s: Profile) => JSON.stringify([REV, 'map', digest, planKey(s)])
export async function mapsFor(file: File): Promise<MapEntry[]> {
  const digest = await fingerprint(file)
  if (!digest) return []
  const list: Entry[] = await request('readonly', (s) => s.index('paper').getAll(digest))
  return list
    .filter(
      (e): e is MapEntry =>
        e.kind === 'map' &&
        !!e.profile &&
        e.id === mapId(digest, e.profile) &&
        !!e.plan &&
        Array.isArray(e.summaries),
    )
    .sort((a, b) => b.saved - a.saved)
}

// Explicit allowlist below. No full paper, raw file, questions or API keys.
async function write(item: Entry, settings: Settings) {
  const key = settings.key.trim()
  if (!item.digest || (key.length >= 8 && JSON.stringify(item).includes(key))) return false
  try {
    await request('readwrite', (s) => s.put(item))
    return true
  } catch {
    return false
  }
}
export async function rememberMap(p: Paper, s: Settings) {
  if (!p.fingerprint || p.structure?.source !== 'model') return false
  if (p.nodes.some((n) => p.requestEstimates?.[n.id] !== 0 && !n.modelFields?.includes('summary')))
    return false
  const summaries = p.nodes
    .filter((n) => n.modelFields?.includes('summary'))
    .map(({ id, summary }) => ({ id, summary }))
  if (!summaries.length) return false
  const digest = p.fingerprint
  return write(
    {
      kind: 'map',
      digest,
      id: mapId(digest, s),
      profile: profile(s),
      saved: Date.now(),
      plan: planOf(p.structure),
      sourceMap: p.sourceMap,
      summaries,
    },
    s,
  )
}

async function detailId(p: Paper, n: Result, s: Profile) {
  const context = await sha(
    JSON.stringify([
      n.id,
      n.label,
      n.statement,
      n.dependencies,
      p.mainId,
      p.structure?.mainIds,
      p.structure?.secondaryIds,
      p.structure?.overview,
    ]),
  )
  return JSON.stringify([REV, 'detail', p.fingerprint, planKey(s), context])
}
export async function findDetail(p: Paper, n: Result, s: Profile) {
  if (!p.fingerprint) return
  try {
    const id = await detailId(p, n, s)
    const entry: Entry | undefined = await request('readonly', (store) => store.get(id))
    if (
      entry?.kind === 'detail' &&
      entry.digest === p.fingerprint &&
      sameProfile(s, entry.profile) &&
      typeof entry.meaning === 'string' &&
      entry.meaning.trim() &&
      typeof entry.role === 'string' &&
      entry.role.trim()
    ) {
      return { meaning: entry.meaning, role: entry.role }
    }
  } catch {
    /* Private browsing may disable IndexedDB. Keep in-memory reuse. */
  }
}
export async function rememberDetail(
  p: Paper,
  n: Result,
  s: Settings,
  meaning: string,
  role: string,
) {
  if (!p.fingerprint || !meaning.trim() || !role.trim()) return false
  return write(
    {
      kind: 'detail',
      digest: p.fingerprint,
      id: await detailId(p, n, s),
      profile: profile(s),
      saved: Date.now(),
      meaning,
      role,
    },
    s,
  )
}

export async function restore(file: File, saved: MapEntry, signal: AbortSignal): Promise<Paper> {
  if (saved.digest !== (await fingerprint(file))) throw Error()
  const prefix = new Blob([
    JSON.stringify({
      ...saved.sourceMap,
      digest: saved.digest,
      plan: saved.plan,
    }),
  ])
  const response = await fetch('/api/parse', {
    method: 'POST',
    body: new Blob([prefix, file]),
    signal,
    headers: {
      'X-Atom-Filename': encodeURIComponent(file.name),
      'X-Atom-Workflow': 'focus',
      'X-Atom-Context': String(prefix.size),
    },
  })
  if (!response.ok) throw Error()
  const p: Paper = await response.json()
  if (
    p.structure?.source !== 'model' ||
    !p.nodes?.length ||
    !p.nodes.some((n) => n.id === p.mainId)
  )
    throw Error()
  const summaries = new Map(saved.summaries.map(({ id, summary }) => [id, summary]))
  for (const n of p.nodes) {
    const summary = summaries.get(n.id)
    if (typeof summary === 'string' && summary.trim()) {
      n.summary = summary
      n.modelFields = ['summary']
    } else if (p.requestEstimates?.[n.id] !== 0) throw Error()
  }
  p.fingerprint = saved.digest
  p.plannedWith = planKey(saved.profile)
  p.mapModel = saved.profile.model
  p.cachedMap = true
  return p
}
export async function inventory(digest?: string) {
  const keys = await request('readonly', (s) =>
    digest ? s.index('paper').getAllKeys(digest) : s.getAllKeys(),
  )
  const maps = keys.filter((k) => String(k).includes('"map",')).length
  return { maps, details: keys.length - maps }
}
export async function clearLocal(digest?: string) {
  if (!digest) return request('readwrite', (s) => s.clear())
  const conn = await openDB()
  return new Promise<void>((resolve, reject) => {
    const tx = conn.transaction(STORE, 'readwrite')
    const cursor = tx.objectStore(STORE).index('paper').openCursor(digest)
    cursor.onsuccess = () => {
      const c = cursor.result
      if (c) {
        c.delete()
        c.continue()
      }
    }
    tx.oncomplete = () => resolve()
    tx.onabort = tx.onerror = () => reject(Error())
  })
}

// Restore details before showing the graph to color all previously read nodes.
export async function fillDetails(p: Paper, s: Profile) {
  if (!p.fingerprint) return
  const digest = p.fingerprint
  const entries: Entry[] = await request('readonly', (store) => store.index('paper').getAll(digest))
  const saved = new Map(
    entries.filter((e) => e.kind === 'detail' && sameProfile(e.profile, s)).map((e) => [e.id, e]),
  )
  if (!saved.size) return
  await Promise.all(
    p.nodes.map(async (n) => {
      const e = saved.get(await detailId(p, n, s))
      if (
        e?.kind !== 'detail' ||
        typeof e.meaning !== 'string' ||
        !e.meaning.trim() ||
        typeof e.role !== 'string' ||
        !e.role.trim()
      )
        return
      Object.assign(n, profile(s), {
        meaning: e.meaning,
        role: e.role,
        detailCached: true,
        modelAnnotated: true,
        modelFields: [...(n.modelFields || []).filter((k) => k === 'summary'), 'meaning', 'role'],
      })
    }),
  )
}
