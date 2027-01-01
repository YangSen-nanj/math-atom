export interface Equation {
  type: 'equation'
  number?: string
  definition?: boolean
  rawLayout?: string
  page?: number
  lines: {
    tex: string
    refs?: string[]
    rawRow?: number
    relation?: string
    relationColumn?: number
    trivial?: boolean
    authorMethod?: string
  }[]
}
export type KnowledgeTrace = {
  enabled: boolean
  hits: { id: string; title: string; reason: string; tip: string }[]
  version: string
}
export interface Result {
  detailCached?: boolean
  detailError?: string
  makb?: KnowledgeTrace
  id: string
  kind: 'theorem' | 'lemma' | 'proposition' | 'corollary' | 'claim'
  label: string
  title: string
  section?: string
  sectionType?: 'proof' | 'supplement'
  subsections?: string[]
  proofSections?: string[]
  proofRoots?: string[]
  rank?: 'main' | 'secondary'
  summary: string
  statement: string
  meaning: string
  role: string
  assumptions: string[]
  dependencies: string[]
  external: string[]
  proof: (Equation | { type: 'text'; text: string })[]
  page?: number
  proofPage?: number
  proofEndPage?: number
  statementEndPage?: number
  statementEquations?: string[]
  proofEquations?: string[]
  equationDependencies?: { target: string; number: string; source: 'statement' | 'proof' }[]
  pdfLayoutLoss?: boolean
  statementLayoutLoss?: boolean
  leadIn?: string
  modelFields?: string[]
  locatedBy?: 'model'
  modelAnnotated?: boolean
  model?: string
  provider?: string
  effort?: Effort
  modelEvidence?: { target: string; external: boolean; kind: string; quote: string }[]
}
export interface Citation {
  id: string
  label: string
  title: string
  authors: string
  year?: string
}
export type Structure = {
  mainIds: string[]
  secondaryIds: string[]
  overview: string
  source: 'local' | 'model'
  explicitMainIds?: string[]
  explicitSecondaryIds?: string[]
  sections?: string[]
  contributions?: string[]
  abstract?: string
}
export interface Paper {
  fingerprint?: string
  autoDetail?: boolean
  cachedMap?: boolean
  fromArchive?: boolean
  example?: boolean
  offlineProfile?: Profile
  texMacros?: Record<string, string>
  titleFromFile?: boolean
  sourcePages?: Record<string, number>
  structure?: Structure
  id: string
  title: string
  authors: string
  year?: string
  mainId: string
  nodes: Result[]
  references: Citation[]
  warnings?: string[]
  modelUsed?: string
  mapModel?: string
  sourceMap?: { anchors: unknown[]; links: unknown[]; digest: string }
  requestEstimates?: Record<string, number>
  plannedWith?: string
  links?: Record<string, string>
}
export type Tab = 'statement' | 'conditions' | 'proof'
export type Choose = (id: string, tab?: Tab, equation?: string, navigateOnly?: boolean) => void
export type Effort = 'default' | 'off' | 'low' | 'standard' | 'high' | 'max'
export type Provider = {
  id: string
  name: string
  url: string
  model: string
  keyRequired: boolean
  efforts: { value: Effort; label: string }[]
  defaultEffort: Effort
  tip?: string
}
export type Settings = {
  makb: boolean
  enabled: boolean
  provider: string
  model: string
  key: string
  effort: Effort
  timeout: number
}
export type Profile = Pick<Settings, 'provider' | 'model' | 'effort'>
export const sampleId = 'gradient-descent'
export const label = (node: Result, main: string) => {
  if (node.proofSections?.length) return '主定理'
  const primary = node.id === main || node.rank === 'main'
  if (!primary && node.rank !== 'secondary') return node.label
  return node.label.startsWith('定理')
    ? (primary ? '主' : '副') + node.label
    : (primary ? '主结论 · ' : '副结论 · ') + node.label
}
export function ranked(paper: Paper): Paper {
  const main = new Set(paper.structure?.mainIds || [paper.mainId])
  const secondary = new Set(paper.structure?.secondaryIds || [])
  return {
    ...paper,
    nodes: paper.nodes.map((n) => ({
      ...n,
      rank: main.has(n.id) ? 'main' : secondary.has(n.id) ? 'secondary' : undefined,
    })),
  }
}
export function ready(config: Settings, provider?: Provider) {
  return (
    !!provider &&
    !!config.model.trim() &&
    (!provider.keyRequired || !!config.key.trim()) &&
    (!config.key.trim() || /^[!-~]+$/.test(config.key.trim()))
  )
}
export const nodeKind = (node: Result, main: string) =>
  node.sectionType
    ? node.sectionType
    : node.id === main || node.rank === 'main'
      ? 'main'
      : node.rank === 'secondary'
        ? 'secondary-theorem'
        : node.kind
export const nodeTitle = (n: Result) => (n.title && n.title !== n.label ? n.title : n.label)
