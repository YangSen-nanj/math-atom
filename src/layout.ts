import type { Paper } from './types'

export type LayoutItem = {
  id: string
  ref: boolean
  x: number
  y: number
  width: number
  height: number
  key: string
}
type Edge = { from: LayoutItem; to: LayoutItem; lane?: number }
type Section = { title: string; y: number; count: number }
type Layout = {
  items: LayoutItem[]
  edges: Edge[]
  sections: Section[]
  mainCount: number
  width: number
  height: number
}
const isRef = (key: string) => key.startsWith('ref:')

// A result is placed just once, even when several proofs share it. Only
// explicit prerequisites generate edges. In particular proximity in a
// section and sharing a citation never create a theorem-to-theorem edge.
export function layout(
  paper: Paper,
  focus: string,
  narrow = false,
  compact = false,
  rootOnly = false,
  columns = narrow ? 2 : 3,
): Layout {
  // Reserve space for an extra line of inline mathematics and wrapped section titles.
  const cardHeight = !!paper.modelUsed ? 182 : 144
  const rowGap = compact ? 59 : 84
  const colGap = narrow ? 22 : 36
  const cardWidth = narrow ? 230 : 244
  const size = (key: string) => (key === focus ? 306 : cardWidth)
  const all = new Set(paper.nodes.map((n) => n.id))
  const refs = new Set(paper.references.map((r) => r.id))
  const adj = new Map<string, string[]>()
  for (const node of paper.nodes) {
    const children = [
      ...(node.proofRoots || []),
      ...node.dependencies.filter((d) => all.has(d) && d !== node.id),
      ...node.external.filter((d) => refs.has(d)).map((d) => 'ref:' + d),
    ]
    adj.set(node.id, [...new Set(children)])
  }
  // Only references actually used as premises belong on the graph.
  for (const children of adj.values()) {
    for (const d of children) if (!adj.has(d)) adj.set(d, [])
  }
  const main = new Set([all.has(focus) ? focus : paper.nodes[0]?.id].filter(Boolean))
  for (const id of paper.structure?.mainIds || []) if (all.has(id)) main.add(id)
  for (const key of main) for (const d of adj.get(key) || []) main.add(d)
  const mainCount = [...main].filter((key) => !isRef(key)).length
  const sections: Section[] = []
  const items = new Map<string, LayoutItem>()
  let width = 0
  let height = 0

  // Longest path within each component. A wide level wraps at the viewport's
  // column limit, so a long paper can be read by scrolling down the canvas.
  function component(keys: string[], isolated = false) {
    const degree = new Map(keys.map((k) => [k, 0]))
    for (const key of keys) {
      for (const d of adj.get(key)!) if (degree.has(d)) degree.set(d, degree.get(d)! + 1)
    }
    const depth = new Map<string, number>()
    const queue = keys.filter((key) => !degree.get(key))
    for (const key of queue) {
      for (const d of adj.get(key)!) {
        if (!degree.has(d)) continue
        depth.set(d, Math.max(depth.get(d) || 0, (depth.get(key) || 0) + 1))
        degree.set(d, degree.get(d)! - 1)
        if (!degree.get(d)) queue.push(d)
      }
    }
    const levels: string[][] = []
    for (const key of keys) (levels[depth.get(key) || 0] ??= []).push(key)
    const rows = levels.flatMap((level) =>
      Array.from({ length: Math.ceil(level.length / columns) }, (_, i) =>
        level.slice(i * columns, (i + 1) * columns),
      ),
    )
    const widths = rows.map((row) => row.reduce((w, k) => w + size(k) + colGap, -colGap))
    const gap = isolated ? 24 : rowGap
    const w = Math.max(0, ...widths)
    const h = Math.max(0, rows.length * (cardHeight + gap) - gap)
    function place(x: number, y: number) {
      rows.forEach((row, index) => {
        let left = x + (isolated ? 0 : (w - widths[index]) / 2)
        for (const key of row) {
          items.set(key, {
            key,
            id: isRef(key) ? key.slice(4) : key,
            ref: isRef(key),
            x: left,
            y: y + index * (cardHeight + gap),
            width: size(key),
            height: cardHeight,
          })
          left += size(key) + colGap
        }
      })
    }
    return { w, h, place }
  }

  // Keep separate dependency chains adjacent when they fit side by side.
  // A row of unlinked statements has no connectors or implied prerequisites.
  const root = component([...main])
  const maxWidth = Math.max(root.w, (cardWidth + colGap) * columns - colGap)
  const groups: ReturnType<typeof component>[] = []
  const isolated: string[] = []
  if (!rootOnly && mainCount < paper.nodes.length) {
    const neighbors = new Map<string, string[]>()
    for (const k of adj.keys()) if (!main.has(k)) neighbors.set(k, [])
    for (const [k, links] of neighbors) {
      for (const d of adj.get(k)!) {
        links.push(d)
        neighbors.get(d)?.push(k)
      }
    }
    const seen = new Set(main)
    for (const [k, links] of neighbors) {
      if (seen.has(k)) continue
      if (!links.length) {
        isolated.push(k)
        continue
      }
      const keys = [k]
      seen.add(k)
      for (const key of keys) {
        for (const child of neighbors.get(key)!) {
          if (seen.has(child)) continue
          seen.add(child)
          keys.push(child)
        }
      }
      groups.push(component(keys))
    }
  }
  const shelves: { groups: typeof groups; w: number; y: number }[] = []
  function heading(title: string, count: number) {
    sections.push({ title, count, y: height + 28 })
    height += 82
  }
  function addRow(row: typeof groups, w: number) {
    const h = Math.max(...row.map((group) => group.h))
    shelves.push({ groups: row, w, y: height })
    height += h
    width = Math.max(width, w)
  }
  addRow([root], root.w)
  if (groups.length) {
    heading(
      paper.nodes[0]?.proofSections ? '补充内容' : '其他关联结论',
      paper.nodes.length - mainCount - isolated.length,
    )
    let row: typeof groups = []
    let w = 0
    for (const group of groups) {
      if (w && w + colGap + group.w > maxWidth) {
        addRow(row, w)
        height += rowGap
        row = []
        w = 0
      }
      w += (w ? colGap : 0) + group.w
      row.push(group)
    }
    addRow(row, w)
  }
  if (isolated.length) {
    const secondary = new Set(paper.structure?.secondaryIds || [])
    heading(
      paper.nodes[0]?.proofSections
        ? '独立补充内容'
        : isolated.every((key) => secondary.has(key))
          ? '独立的次要结论'
          : '未识别到关联的结论',
      isolated.length,
    )
    const block = component(isolated, true)
    addRow([block], block.w)
  }
  for (const shelf of shelves) {
    let x = (width - shelf.w) / 2
    for (const group of shelf.groups) {
      group.place(x, shelf.y)
      x += group.w + colGap
    }
  }
  const edges: Edge[] = []
  for (const [key, from] of items) {
    for (const d of adj.get(key)!) {
      const to = items.get(d)
      if (to) edges.push({ from, to })
    }
  }
  // Incoming links from outside the main branch need clearance above the root.
  if (edges.some(({ to }) => to.y === 0)) {
    for (const item of items.values()) item.y += 38
    for (const section of sections) section.y += 38
    height += 38
  }
  // Dense papers often cite one result from several non-adjacent levels.
  // Give each originating proof its own lane where possible, so those lines
  // do not all collapse into a single indistinguishable vertical stroke.
  const long = edges.filter(({ from, to }) => to.y - from.y > cardHeight + rowGap || to.y <= from.y)
  if (long.length > 3) {
    const lanes = [new Map<string, number>(), new Map<string, number>()]
    for (const edge of long) {
      const { from, to } = edge
      const side = from.x + from.width / 2 + to.x + to.width / 2 < width ? 0 : 1
      const map = lanes[side]
      if (!map.has(from.key)) map.set(from.key, map.size % 5)
      edge.lane = map.get(from.key)
    }
    for (const item of items.values()) item.x += 24
    width += 48
  }
  return { items: [...items.values()], edges, sections, mainCount, width, height }
}

export function path({ from, to, lane }: Edge, graph: Layout) {
  const x1 = from.x + from.width / 2,
    y1 = from.y + from.height
  const x2 = to.x + to.width / 2,
    y2 = to.y - 3
  if (y2 > y1 && y2 - y1 < 130) {
    const mid = (y1 + y2) / 2
    return `M${x1} ${y1} C${x1} ${mid + 15} ${x2} ${mid - 15} ${x2} ${y2}`
  }
  // A detached result may rely on a node in the main branch. Route upward
  // links and edges that skip rows outside the cards, leaving the arrowhead
  // at the prerequisite even when that prerequisite is above its consumer.
  const left = x1 + x2 < graph.width
  const gutter = lane == null ? 16 : 12 - lane * 7
  const side = left ? -gutter : graph.width + gutter
  const end = x2 + (lane == null ? 0 : (left ? -1 : 1) * (20 + lane * 11))
  const bend = 15 + (lane ?? 1) * 3
  const extend = y2 > y1 ? 12 : -12
  return `M${x1} ${y1} C${x1} ${y1 + bend * 1.5} ${side} ${y1 + bend / 2} ${side} ${y1 + bend + extend} V${y2 - bend - extend} C${side} ${y2 - bend / 2} ${end} ${y2 - bend * 1.5} ${end} ${y2}`
}
