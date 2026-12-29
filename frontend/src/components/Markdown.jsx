import { Check, Copy } from 'lucide-react'
import { memo, useMemo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import Highlighter from 'react-syntax-highlighter/dist/esm/prism-async-light'
import theme from 'react-syntax-highlighter/dist/esm/styles/prism/one-dark'
import remarkGfm from 'remark-gfm'
import { useCopy } from '../hooks/useCopy.js'
import { remarkCitations } from '../utils/citations.js'

const CODE_STYLE = { margin: 0, padding: '14px 16px', background: 'transparent', fontSize: 13, lineHeight: 1.6 }
const CODE_FONT = { style: { fontFamily: 'var(--font-mono)', background: 'none' } }

function CodeBlock({ code, language }) {
  const [copied, copy] = useCopy()
  return (
    <div className="overflow-hidden rounded-lg border border-line bg-surface">
      <div className="flex items-center justify-between border-b border-line py-0.5 pr-1 pl-4">
        <span className="label">{language || 'text'}</span>
        <button type="button" className="icon-button" aria-label={copied ? 'Copied' : 'Copy code'} onClick={() => copy(code)}>
          {copied ? <Check className="size-4 text-cyan" /> : <Copy className="size-4" />}
        </button>
      </div>
      <Highlighter language={language || 'text'} style={theme} customStyle={CODE_STYLE} codeTagProps={CODE_FONT}>
        {code}
      </Highlighter>
    </div>
  )
}

function Picture({ src, alt, onOpen }) {
  const [failed, setFailed] = useState(false)
  if (!src || failed) return <span className="text-sm text-muted">Image unavailable{alt ? `: ${alt}` : ''}</span>
  return (
    <button type="button" className="block" aria-label={`Enlarge ${alt || 'image'}`} onClick={() => onOpen({ src, alt })}>
      <img src={src} alt={alt} className="max-h-112 max-w-full rounded-lg" onError={() => setFailed(true)} />
    </button>
  )
}

export default memo(function Markdown({ children, sources, onImage }) {
  const plugins = useMemo(() => [remarkGfm, [remarkCitations, { sources }]], [sources])
  const components = useMemo(
    () => ({
      a: ({ href, children }) => <a href={href} target="_blank" rel="noreferrer">{children}</a>,
      pre: ({ node }) => {
        const code = node.children[0]
        const language = code?.properties?.className?.[0]?.replace('language-', '')
        const text = (code?.children ?? []).map((child) => child.value).join('')
        return <CodeBlock code={text.replace(/\n$/, '')} language={language} />
      },
      code: ({ children }) => <code className="inline">{children}</code>,
      table: ({ children }) => <div className="overflow-x-auto"><table>{children}</table></div>,
      img: ({ src, alt }) => <Picture key={src} src={src} alt={alt} onOpen={onImage} />,
    }),
    [onImage],
  )
  return (
    <div className="prose">
      <ReactMarkdown remarkPlugins={plugins} components={components}>{children}</ReactMarkdown>
    </div>
  )
})
