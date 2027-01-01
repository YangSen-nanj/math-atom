import { Children, createContext, memo, useContext, type ReactNode } from 'react'
import ReactMarkdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import { Formula, references, type RichProps } from './Math'

// Translate common TeX delimiters before Markdown consumes backslashes.
// Code spans and fenced examples stay literal. Keep table cells on one line.
export function mathMarkdown(source: string) {
  return source.replace(
    /(```[\s\S]*?```|~~~[\s\S]*?~~~|`+[^`\n]*`+)|\\\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\]|\$\$([\s\S]*?)\$\$/g,
    (match, code, inline, bracketed, dollars, offset) => {
      if (code) return match
      if (inline !== undefined) return '$' + inline.trim() + '$'
      const tex = (bracketed ?? dollars).trim()
      const prefix = source.slice(source.lastIndexOf('\n', offset - 1) + 1, offset)
      if (/^\s*\|/.test(prefix)) return '$' + tex.replace(/\n/g, ' ') + '$'
      return '\n\n$$\n' + tex + '\n$$\n\n'
    },
  )
}

// Links are internal, numbered references only. User- or model-supplied
// Markdown cannot request images, navigate to a URL, or introduce raw HTML.
// Keep element types stable during progress updates and toast dismissal.
// Replacing the paragraph element would clear a browser selection mid-drag.
const LinkContext = createContext<RichProps>({})
function Linked({ children }: { children?: ReactNode }) {
  const links = useContext(LinkContext)
  return Children.map(children, (child) =>
    typeof child === 'string' ? references(child, links) : child,
  )
}
// Route inline math and display math through the same renderer as the
// graph and proof rows. Ordinary fenced code remains literal.
const elements: Components = {
  pre: ({ node, children }) => {
    const child = node?.children[0]
    if (
      child?.type === 'element' &&
      child.tagName === 'code' &&
      Array.isArray(child.properties.className) &&
      child.properties.className.includes('language-math')
    )
      return <>{children}</>
    return <pre>{children}</pre>
  },
  code: ({ className, children }) => {
    const classes = className?.split(/\s+/)
    if (classes?.includes('language-math') && typeof children === 'string')
      return (
        <Formula tex={children.replace(/\n$/, '')} display={!classes.includes('math-inline')} />
      )
    return <code className={className}>{children}</code>
  },
  p: ({ children }) => (
    <p>
      <Linked>{children}</Linked>
    </p>
  ),
  li: ({ children }) => (
    <li>
      <Linked>{children}</Linked>
    </li>
  ),
  strong: ({ children }) => (
    <strong>
      <Linked>{children}</Linked>
    </strong>
  ),
  em: ({ children }) => (
    <em>
      <Linked>{children}</Linked>
    </em>
  ),
  del: ({ children }) => (
    <del>
      <Linked>{children}</Linked>
    </del>
  ),
  h1: ({ children }) => (
    <h4>
      <Linked>{children}</Linked>
    </h4>
  ),
  h2: ({ children }) => (
    <h4>
      <Linked>{children}</Linked>
    </h4>
  ),
  h3: ({ children }) => (
    <h5>
      <Linked>{children}</Linked>
    </h5>
  ),
  h4: ({ children }) => (
    <h5>
      <Linked>{children}</Linked>
    </h5>
  ),
  h5: ({ children }) => (
    <h6>
      <Linked>{children}</Linked>
    </h6>
  ),
  h6: ({ children }) => (
    <h6>
      <Linked>{children}</Linked>
    </h6>
  ),
  th: ({ children }) => (
    <th>
      <Linked>{children}</Linked>
    </th>
  ),
  td: ({ children }) => (
    <td>
      <Linked>{children}</Linked>
    </td>
  ),
  table: ({ children }) => (
    <div className="table-scroll">
      <table>{children}</table>
    </div>
  ),
  a: ({ children }) => (
    <span>
      <Linked>{children}</Linked>
    </span>
  ),
  img: ({ alt }) => <span>{alt}</span>,
}
const MarkdownBody = memo(function MarkdownBody({ text }: { text: string }) {
  return (
    <div className="markdown">
      <ReactMarkdown
        skipHtml
        urlTransform={() => ''}
        components={elements}
        remarkPlugins={[remarkGfm, remarkMath]}
      >
        {mathMarkdown(text)}
      </ReactMarkdown>
    </div>
  )
})
export function Markdown({ text = '', ...links }: RichProps) {
  return (
    <LinkContext.Provider value={links}>
      <MarkdownBody text={text} />
    </LinkContext.Provider>
  )
}
