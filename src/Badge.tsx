import { Route, BookOpen, Crown, Diamond, Layers2, Triangle } from 'lucide-react'
import { nodeKind, label, type Result } from './types'

export function Badge({ node, main }: { node: Result; main: string }) {
  const kind = nodeKind(node, main)
  const Icon =
    node.sectionType === 'proof'
      ? Route
      : node.sectionType === 'supplement'
        ? BookOpen
        : kind === 'main'
          ? Crown
          : kind === 'proposition'
            ? Triangle
            : kind === 'theorem' || kind === 'secondary-theorem'
              ? Layers2
              : Diamond
  return (
    <span className={'badge ' + kind}>
      <Icon size={14} strokeWidth={2.2} />
      {label(node, main)}
    </span>
  )
}

export function RefBadge() {
  return (
    <span className="badge reference">
      <BookOpen size={14} />
      外部文献
    </span>
  )
}
