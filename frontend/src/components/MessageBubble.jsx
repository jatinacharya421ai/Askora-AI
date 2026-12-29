import { Check, Copy, Download, FileText, PanelRight } from 'lucide-react'
import { memo, useEffect, useState } from 'react'
import { useDispatch } from 'react-redux'
import { useCopy } from '../hooks/useCopy.js'
import { artifactToggled } from '../redux/ui.slice.js'
import { AGENTS } from '../utils/agents.js'
import { credits, fileUrl } from '../utils/format.js'
import Lightbox from './Lightbox.jsx'
import Markdown from './Markdown.jsx'

const WAITING = ['Reading your message…', 'Choosing a specialist…', 'Working on it…', 'Putting it together…']
const CYCLE_MS = 1800
const COLD_START_MS = 6000

function Waiting({ status }) {
  const [step, setStep] = useState(0)
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const cycle = setInterval(() => setStep((value) => value + 1), CYCLE_MS)
    const hint = setTimeout(() => setSlow(true), COLD_START_MS)
    return () => {
      clearInterval(cycle)
      clearTimeout(hint)
    }
  }, [])
  const text = status ?? (slow ? 'Waking up the assistant. The first answer can take longer.' : WAITING[step % WAITING.length])
  return <p role="status" className="breathe text-sm text-muted">{text}</p>
}

function Attachments({ items, onImage }) {
  const files = items.filter((item) => item.kind === 'generated' || !item.mime.startsWith('image/'))
  const pictures = items.filter((item) => !files.includes(item))
  return (
    <div className="flex flex-wrap gap-2">
      {pictures.map((item) => (
        <button
          key={fileUrl(item)}
          type="button"
          aria-label={`Enlarge ${item.name}`}
          onClick={() => onImage({ src: fileUrl(item), alt: item.name })}
        >
          <img src={fileUrl(item)} alt={item.name} className="max-h-56 max-w-full rounded-lg" />
        </button>
      ))}
      {files.map((item) => {
        const Icon = item.kind === 'generated' ? Download : FileText
        return (
          <a
            key={fileUrl(item)}
            href={fileUrl(item)}
            target="_blank"
            rel="noreferrer"
            className="flex min-h-10 max-w-full items-center gap-2.5 rounded-lg border border-line bg-surface px-3 text-sm hover:bg-raised"
          >
            <Icon className="size-4 shrink-0 text-cyan" aria-hidden="true" />
            <span className="truncate">{item.name}</span>
          </a>
        )
      })}
    </div>
  )
}

function Sources({ items }) {
  return (
    <ol className="space-y-1.5 border-t border-line pt-3 text-sm" aria-label="Sources">
      {items.map((source, index) => (
        <li key={`${index}-${source.url}`} className="flex gap-3">
          <span className="label pt-0.5">{index + 1}</span>
          <a href={source.url} target="_blank" rel="noreferrer" className="min-w-0 truncate text-muted hover:text-white">{source.title}</a>
        </li>
      ))}
    </ol>
  )
}

function Gallery({ images, onImage }) {
  const [broken, setBroken] = useState([])
  const shown = images.filter((src) => !broken.includes(src))
  if (shown.length === 0) return null
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {shown.map((src, index) => (
        <button key={src} type="button" aria-label={`Enlarge web image ${index + 1}`} onClick={() => onImage({ src, alt: 'Image from the web' })}>
          <img
            src={src}
            alt=""
            loading="lazy"
            referrerPolicy="no-referrer"
            className="aspect-square w-full rounded-lg object-cover"
            onError={() => setBroken((list) => [...list, src])}
          />
        </button>
      ))}
    </div>
  )
}

function Assistant({ message, latest, onImage }) {
  const dispatch = useDispatch()
  const [copied, copy] = useCopy()
  const { agent, artifacts, attachments, content, error, images, pending, sources, stopped } = message
  const { label, icon: Icon, cost: listed } = AGENTS[agent] ?? {}
  const cost = message.cost ?? listed
  return (
    <article className="space-y-3" aria-label="Assistant" aria-busy={pending || undefined}>
      {label && (
        <p className="label flex items-center gap-2">
          <Icon className="size-3.5" aria-hidden="true" />{label}
          {!error && !stopped && cost && <span className="text-muted">{credits(cost)}</span>}
        </p>
      )}
      {images.length > 0 && <Gallery images={images} onImage={onImage} />}
      {content && <Markdown sources={sources} onImage={onImage}>{content}</Markdown>}
      {pending && (!content || message.status) && <Waiting status={message.status} />}
      {attachments.length > 0 && <Attachments items={attachments} onImage={onImage} />}
      {artifacts.length > 0 && latest && (
        <button type="button" className="quiet-button" onClick={() => dispatch(artifactToggled(true))}>
          <PanelRight className="size-4" />Open project
        </button>
      )}
      {sources.length > 0 && <Sources items={sources} />}
      {stopped && <p className="text-sm text-muted">{content ? 'Stopped. The part above is saved.' : 'Stopped.'}</p>}
      {error && (
        <div className="border-l-2 border-danger pl-3 text-sm">
          <p className="font-medium">{error.title}</p>
          <p className="text-muted">{error.message}{error.notCharged && ' You were not charged.'}</p>
        </div>
      )}
      {content && !pending && (
        <button type="button" className="icon-button -ml-2" aria-label={copied ? 'Copied' : 'Copy reply'} onClick={() => copy(content)}>
          {copied ? <Check className="size-4 text-cyan" /> : <Copy className="size-4" />}
        </button>
      )}
    </article>
  )
}

export default memo(function MessageBubble({ message, latest }) {
  const [image, setImage] = useState(null)
  return (
    <>
      {message.role === 'user' ? (
        <article className="ml-auto flex w-fit max-w-[85%] flex-col items-end gap-2" aria-label="You">
          {message.attachments.length > 0 && <Attachments items={message.attachments} onImage={setImage} />}
          {message.content && (
            <p className="rounded-2xl bg-raised px-4 py-2.5 text-[15px] leading-relaxed wrap-anywhere whitespace-pre-wrap">{message.content}</p>
          )}
        </article>
      ) : (
        <Assistant message={message} latest={latest} onImage={setImage} />
      )}
      {image && <Lightbox image={image} onClose={() => setImage(null)} />}
    </>
  )
})
