import { createContext, Fragment, memo, useContext, useEffect, type ReactNode } from 'react'
import katex from 'katex'
import 'katex/dist/katex.min.css'

export type MacroTable = Record<string, string>
export const TexContext = createContext<{
  macros?: MacroTable
  report?: (names: string[]) => void
}>({})

// Keep the source in the MathML annotation for selection and copying. Never
// interpolate the TeX itself into HTML. Each call owns its KaTeX macro table.
function typeset(tex: string, display: boolean, macros?: MacroTable) {
  const fallback: MacroTable = {}
  const missing: string[] = []
  for (;;) {
    try {
      const html = katex.renderToString(tex, {
        displayMode: display,
        throwOnError: true,
        trust: false,
        strict: 'ignore',
        maxExpand: 350,
        maxSize: 12,
        macros: { ...macros, ...fallback },
      })
      return { html, missing }
    } catch (error) {
      const message = error instanceof Error ? error.message : ''
      const name = message.match(
        /Undefined control sequence:\s*(\\[a-zA-Z]{1,48})(?![a-zA-Z])/u,
      )?.[1]
      if (!name || missing.length >= 8 || fallback[name]) return { html: '', missing }
      // A missing symbol must not erase the rest of a valid formula. Show
      // its command explicitly, with no mathematical interpretation.
      missing.push(name)
      fallback[name] = '\\textcolor{#925607}{\\mathtt{\\backslash ' + name.slice(1) + '}}'
    }
  }
}

export const Formula = memo(function Formula({
  tex,
  display = false,
}: {
  tex: string
  display?: boolean
}) {
  const { macros, report } = useContext(TexContext)
  const { html, missing } = typeset(tex, display, macros)
  const names = missing.join(' ')
  useEffect(() => {
    if (names && report) report(names.split(' '))
  }, [names, report])
  const title = names ? '未找到 ' + names + ' 的定义，已保留命令名。' : undefined
  if (!html)
    return (
      <code className="unparsed" title={title || '此公式暂时无法排版，已保留原文。'}>
        {tex}
      </code>
    )
  return (
    <span
      className={
        display ? 'display-math' : tex.length < 24 ? 'inline-math compact-math' : 'inline-math'
      }
      title={title}
      data-missing-tex={names || undefined}
      dangerouslySetInnerHTML={{ __html: html }}
    />
  )
})

export type RichProps = {
  text?: string
  onRef?: (id: string) => void
  numbers?: string[]
  onNode?: (id: string) => void
  nodes?: { id: string; label: string; sectionType?: string }[]
}

const names: Record<string, string> = {
  lemma: '引理',
  theorem: '定理',
  proposition: '命题',
  corollary: '推论',
  claim: '断言',
}
const canonical = (token: string) =>
  token
    .replace(/\s/g, '')
    .replace(/^(?:主|副)定理/, '定理')
    .replace(/^[a-z]+/i, (word) => names[word.toLowerCase()] || word)

// Only link ordinary prose, never code, math or a guessed document location.
export function references(t: string, { onRef, numbers, nodes, onNode }: RichProps): ReactNode {
  if (!onRef && !onNode) return t
  const pieces = t.split(
    /(第\s*\d{1,3}\s*节|[（(][\w.\-]+[)）]|(?:[主副]?定理|引理|命题|推论|断言|Theorem|Lemma|Proposition|Corollary|Claim|(?:公式|式|Equation|Eq\.?))\s*[A-Z]?\d+(?:\.\d+)*[a-z]?)/gi,
  )
  return pieces.map((s, i) => {
    if (i % 2 === 0) return s
    const num = /^[（(]/.test(s) ? s.slice(1, -1) : s.replace(/^(?:公式|式|Equation|Eq\.?)\s*/i, '')
    if (onRef && numbers?.includes(num)) {
      return (
        <button className="inline-link" key={i} onClick={() => onRef(num)} title={'查看公式 ' + s}>
          {s}
        </button>
      )
    }
    const section = s.match(/^第\s*(\d+)\s*节$/)
    if (section && onNode) {
      const dest = nodes?.find(
        (n) => n.sectionType && Number(n.label.split(' ')[1]) === Number(section[1]),
      )
      if (dest)
        return (
          <button className="inline-link" key={i} onClick={() => onNode(dest.id)}>
            {s}
          </button>
        )
    }
    const matches = nodes?.filter((n) => canonical(n.label) === canonical(s))
    if (onNode && matches?.length === 1)
      return (
        <button className="inline-link" key={i} onClick={() => onNode(matches[0].id)}>
          {s}
        </button>
      )
    return s
  })
}

export function Rich({ text = '', ...links }: RichProps) {
  return (
    <>
      {text
        .split(/(\$\$[\s\S]+?\$\$|\$[^$]+?\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\))/g)
        .map((part, i) => {
          if (i % 2 === 0) return <Fragment key={i}>{references(part, links)}</Fragment>
          const display = part.startsWith('$$') || part.startsWith('\\[')
          const k = part[0] === '$' && !display ? 1 : 2
          return <Formula key={i} tex={part.slice(k, -k)} display={display} />
        })}
    </>
  )
}
