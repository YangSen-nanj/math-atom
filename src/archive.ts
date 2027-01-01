import * as v from 'valibot'
import { sampleId, ranked, type Paper, type Tab } from './types'
import { fingerprint, sha } from './localCache'
import type { Extra } from './TexSettings'
import type { SavedQuestion } from './Ask'

// Signature, SHA-256 hex digest, big-endian JSON length, UTF-8 manifest,
// then unmodified source files. No credentials or live settings.
const signature = 'MathAtom/1\n'
const MB = 1024 * 1024
const limit = 128 * MB
const invalid = '结果文件损坏或格式不受支持。请重新选择完整的 .mathatom 文件。'
export class ArchiveError extends Error {}
function check(valid: unknown, message = invalid): asserts valid {
  if (!valid) throw new ArchiveError(message)
}
const str = v.string(),
  opt = v.optional(str),
  flag = v.optional(v.boolean())
const list = v.array(str),
  names = v.optional(list)
const integer = v.pipe(v.number(), v.integer(), v.minValue(0))
const page = v.optional(v.pipe(integer, v.maxValue(10000)))
const identifier = v.pipe(
  str,
  v.minLength(1),
  v.maxLength(200),
  v.check((s) => !['__proto__', 'prototype', 'constructor', 'original'].includes(s)),
)
const hash = v.pipe(str, v.regex(/^[a-f0-9]{64}$/))
const macros = v.record(v.pipe(str, v.regex(/^\\[a-zA-Z]{1,48}$/)), v.pipe(str, v.maxLength(2048)))
const proof = v.variant('type', [
  v.object({ type: v.literal('text'), text: str }),
  v.object({
    type: v.literal('equation'),
    number: opt,
    definition: flag,
    rawLayout: opt,
    page,
    lines: v.array(
      v.object({
        tex: str,
        refs: names,
        rawRow: v.optional(integer),
        relation: opt,
        relationColumn: v.optional(integer),
        trivial: flag,
        authorMethod: opt,
      }),
    ),
  }),
])
const node = v.object({
  id: identifier,
  label: str,
  title: str,
  statement: str,
  summary: str,
  role: str,
  meaning: str,
  kind: v.picklist(['theorem', 'lemma', 'proposition', 'corollary', 'claim']),
  assumptions: list,
  dependencies: list,
  external: list,
  proof: v.array(proof),
  page,
  proofPage: page,
  proofEndPage: page,
  statementEndPage: page,
  leadIn: opt,
  proofEquations: names,
  statementEquations: names,
  proofSections: names,
  proofRoots: names,
  section: opt,
  sectionType: v.optional(v.picklist(['proof', 'supplement'])),
  subsections: names,
  equationDependencies: v.optional(
    v.array(
      v.object({
        target: str,
        source: v.picklist(['statement', 'proof']),
        number: str,
      }),
    ),
  ),
  pdfLayoutLoss: flag,
  statementLayoutLoss: flag,
  modelFields: names,
  modelAnnotated: flag,
  model: opt,
  provider: opt,
  effort: v.optional(v.picklist(['default', 'off', 'low', 'standard', 'high', 'max'])),
  locatedBy: v.optional(v.literal('model')),
  modelEvidence: v.optional(
    v.array(v.object({ target: str, external: v.boolean(), kind: str, quote: str })),
  ),
})
const reference = v.object({ id: identifier, label: str, title: str, authors: str, year: opt })
const graph = v.object({
  id: identifier,
  title: str,
  authors: str,
  year: opt,
  titleFromFile: flag,
  mainId: identifier,
  nodes: v.pipe(v.array(node), v.minLength(1), v.maxLength(300)),
  references: v.array(reference),
  warnings: names,
  mapModel: opt,
  modelUsed: opt,
  example: flag,
  sourcePages: v.optional(v.record(str, integer)),
  texMacros: v.optional(macros),
  requestEstimates: v.optional(v.record(identifier, integer)),
  structure: v.optional(
    v.object({
      mainIds: list,
      secondaryIds: list,
      overview: str,
      source: v.picklist(['model', 'local']),
      explicitMainIds: names,
      explicitSecondaryIds: names,
      sections: names,
      contributions: names,
      abstract: opt,
    }),
  ),
  sourceMap: v.optional(
    v.object({
      digest: hash,
      anchors: v.array(
        v.object({
          start: integer,
          end: integer,
          kind: str,
          quote: str,
          proofStart: v.optional(integer),
          proofEnd: v.optional(integer),
          proofQuote: opt,
        }),
      ),
      links: v.array(v.object({ from: str, to: str, quote: str })),
    }),
  ),
  links: v.optional(v.record(identifier, identifier)),
})
const question = v.object({
  node: str,
  question: str,
  answer: str,
  model: str,
  pass: v.object({
    selection: str,
    before: str,
    after: str,
    pdf: v.boolean(),
    page,
    number: opt,
    crop: v.optional(
      v.object({
        asText: v.boolean(),
        image: v.pipe(
          str,
          v.maxLength(6 * MB),
          v.regex(/^data:image\/png;base64,iVBORw0KGgo[A-Za-z0-9+/]*={0,2}$/),
        ),
      }),
    ),
  }),
})
const cursor = v.object({
  id: str,
  tab: v.picklist(['statement', 'conditions', 'proof']),
  equation: opt,
  original: v.boolean(),
  page,
})
const item = v.object({
  fileName: v.pipe(
    str,
    v.regex(/\.(pdf|tex)$/i),
    v.check((s) => !/[\/\\\x00-\x1f]/.test(s)),
  ),
  size: v.pipe(integer, v.minValue(1), v.maxValue(12 * MB)),
  digest: hash,
  paper: graph,
  questions: v.array(question),
  extra: v.optional(v.object({ text: str, definitions: macros })),
})
const schema = v.object({
  created: str,
  position: cursor,
  documents: v.pipe(v.array(item), v.minLength(1), v.maxLength(100)),
})
type Manifest = v.InferOutput<typeof schema>
export type Position = { id: string; tab: Tab; equation?: string; original: boolean; page?: number }
export type DocumentState = { paper: Paper; file: File; questions: SavedQuestion[]; extra?: Extra }
export type Archive = { documents: DocumentState[]; position: Position }
export function relatedPapers(p: Paper, all: Paper[]) {
  const byId = new Map(all.map((n) => [n.id, n]))
  const included = new Set([p])
  for (const doc of included) {
    for (const id of Object.values(doc.links || {})) {
      const ref = byId.get(id)
      if (ref) included.add(ref)
    }
  }
  return [...included]
}

// Object schemas are allowlists for both saving and loading.
function validate(raw: unknown): Manifest {
  const parsed = v.safeParse(schema, raw, { abortEarly: true })
  check(parsed.success)
  const { documents, position } = parsed.output
  const included = new Set(documents.map((d) => d.paper.id))
  check(included.size === documents.length)
  check(documents[0].paper.nodes.some((n) => n.id === position.id))
  for (const { paper: p, questions, digest } of documents) {
    const ids = new Set(p.nodes.map((n) => n.id))
    const refs = new Set(p.references.map((r) => r.id))
    check(ids.size === p.nodes.length && ids.has(p.mainId) && refs.size === p.references.length)
    check(
      p.nodes.every(
        (n) =>
          !n.id.startsWith('ref:') &&
          [...n.dependencies, ...(n.proofRoots || []), ...(n.proofSections || [])].every((k) =>
            ids.has(k),
          ) &&
          n.external.every((k) => refs.has(k)) &&
          (n.equationDependencies || []).every((e) => ids.has(e.target)),
      ),
    )
    check(!p.sourceMap || p.sourceMap.digest === digest)
    check(
      !p.structure ||
        (p.structure.mainIds[0] === p.mainId &&
          [...p.structure.mainIds, ...p.structure.secondaryIds].every((k) => ids.has(k))),
    )
    check(Object.entries(p.links || {}).every(([k, id]) => refs.has(k) && included.has(id)))
    check(questions.every((q) => q.node === 'original' || ids.has(q.node)))
  }
  return parsed.output
}
function secureContext() {
  check(
    globalThis.crypto?.subtle,
    '请通过 http://127.0.0.1 或 HTTPS 访问 Math Atom，才能校验结果文件。',
  )
}

export async function saveArchive({ documents, position }: Archive, key: string) {
  secureContext()
  const included = new Set(documents.map((d) => d.paper.id))
  const data = await Promise.all(
    documents.map(async ({ paper: p, file, questions, extra }) => ({
      paper: {
        ...p,
        example: p.id === sampleId || p.example,
        links: Object.fromEntries(
          Object.entries(p.links || {}).filter(([, id]) => included.has(id)),
        ),
      },
      fileName: file.name,
      size: file.size,
      digest: await fingerprint(file),
      questions,
      extra,
    })),
  )
  check(data.length <= 100, '关联文献过多，请取消勾选关联文献后再保存。')
  let raw: Manifest
  try {
    raw = validate({ documents: data, position, created: new Date().toISOString() })
  } catch {
    throw new ArchiveError('当前阅读数据未通过校验。请保留本页，检查原文、关联文献和问答后重试。')
  }
  const json = JSON.stringify(raw)
  check(
    !key || key.length < 8 || !json.includes(key),
    '内容中检测到当前密钥，请检查模型名称和问答文本。',
  )
  const text = new TextEncoder().encode(json)
  const length = new DataView(new ArrayBuffer(4))
  length.setUint32(0, text.byteLength)
  const body = new Blob([length, text, ...documents.map((d) => d.file)])
  check(
    body.size + signature.length + 64 <= limit,
    '结果文件超过 128 MB，请取消勾选问答或关联文献后重试。',
  )
  const checksum = await sha(await body.arrayBuffer())
  const result = new Blob([signature, checksum, body], { type: 'application/octet-stream' })
  const url = URL.createObjectURL(result)
  const a = document.createElement('a')
  a.download =
    documents[0].file.name.replace(/\.(pdf|tex)$/i, '').replace(/[<>:"/\\|?*]/g, '_') + '.mathatom'
  a.href = url
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 60000)
}
export async function loadArchive(file: File, signal: AbortSignal): Promise<Archive> {
  secureContext()
  check(file.size <= limit, '结果文件超过 128 MB。')
  const offset = signature.length + 64
  const header = await file.slice(0, offset).text()
  check(
    header.startsWith(signature),
    header.startsWith('MathAtom/') ? '此文件由不同版本创建，请使用兼容版本打开。' : invalid,
  )
  const body = await file.slice(offset).arrayBuffer()
  check(body.byteLength > 4 && (await sha(body)) === header.slice(signature.length))
  const length = new DataView(body).getUint32(0)
  check(length > 0 && length < body.byteLength - 4)
  signal.throwIfAborted()
  const { documents, position } = validate(
    JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(new Uint8Array(body, 4, length))),
  )
  let start = offset + 4 + length
  const ids = new Map(documents.map((d) => [d.paper.id, crypto.randomUUID()]))
  const loaded: DocumentState[] = []
  for (const doc of documents) {
    const { fileName, size, digest, paper: p, questions, extra } = doc
    const pdf = /\.pdf$/i.test(fileName)
    const original = new File([file.slice(start, start + size)], fileName, {
      type: pdf ? 'application/pdf' : 'text/plain',
    })
    start += size
    check(original.size === size && (await fingerprint(original)) === digest)
    if (pdf) check((await original.slice(0, 1024).text()).includes('%PDF-'))
    signal.throwIfAborted()
    // An archive cannot change models, enable automatic billing or seed caches.
    const paper = ranked({
      ...p,
      id: ids.get(p.id)!,
      fingerprint: digest,
      fromArchive: true,
      autoDetail: false,
      links: Object.fromEntries(
        Object.entries(p.links || {}).map(([ref, id]) => [ref, ids.get(id)!]),
      ),
      nodes: p.nodes.map((n) => ({
        ...n,
        detailCached: !!(n.modelAnnotated && n.meaning.trim() && n.role.trim()),
      })),
    })
    loaded.push({ paper, file: original, questions, extra })
  }
  check(start === file.size)
  return { documents: loaded, position }
}
