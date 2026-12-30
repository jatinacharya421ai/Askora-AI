import { ArrowUp, FileText, Mic, Paperclip, Square, X } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { sendMessage, stopTurn } from '../features/actions.js'
import { useDictation } from '../hooks/useDictation.js'
import { agentChanged, bannerShown, draftChanged } from '../redux/ui.slice.js'
import { AGENTS, PICKER } from '../utils/agents.js'
import { characterCount, credits, fileSize } from '../utils/format.js'

const ACCEPT = 'application/pdf,image/png,image/jpeg,image/gif,image/webp'
const MAX_FILE_MB = 20
const MAX_CHARS = 8000
const MAX_HEIGHT = 264

function AgentPicker({ value, onChange }) {
  return (
    <>
      <select
        aria-label="Specialist"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="h-9 rounded-lg border border-line bg-surface px-2 text-sm @min-[480px]:hidden"
      >
        {PICKER.map((name) => <option key={name} value={name}>{AGENTS[name].label}</option>)}
      </select>
      <div role="group" aria-label="Specialist" className="hidden gap-0.5 @min-[480px]:flex">
        {PICKER.map((name) => {
          const { label, hint, icon: Icon, cost } = AGENTS[name]
          const active = value === name
          return (
            <button
              key={name}
              type="button"
              aria-pressed={active}
              aria-label={label}
              title={`${label}: ${hint}${cost ? ` (${credits(cost)})` : ''}`}
              onClick={() => onChange(name)}
              className={`flex h-9 items-center gap-2 rounded-lg px-2.5 text-sm ${active ? 'bg-line text-white' : 'text-muted hover:text-white'}`}
            >
              <Icon className="size-4" aria-hidden="true" />{active && label}
            </button>
          )
        })}
      </div>
    </>
  )
}

function FilePreview({ file, onRemove }) {
  const [url, setUrl] = useState(null)
  useEffect(() => {
    if (!file.type.startsWith('image/')) return
    const reader = new FileReader()
    reader.onload = () => setUrl(reader.result)
    reader.readAsDataURL(file)
    return () => reader.abort()
  }, [file])
  return (
    <div className="mx-3 mt-3 flex w-fit max-w-[calc(100%-1.5rem)] items-center gap-3 rounded-lg border border-line py-1 pr-1 pl-2 text-sm">
      {url ? <img src={url} alt="" className="size-9 rounded object-cover" /> : <FileText className="size-5 shrink-0 text-cyan" aria-hidden="true" />}
      <span className="min-w-0 truncate">{file.name}</span>
      <span className="label shrink-0">{fileSize(file.size)}</span>
      <button type="button" className="icon-button shrink-0" aria-label={`Remove ${file.name}`} onClick={onRemove}><X className="size-4" /></button>
    </div>
  )
}

export default function ChatInput() {
  const dispatch = useDispatch()
  const { draft, agent } = useSelector((state) => state.ui)
  const { pending, loading } = useSelector((state) => state.messages)
  const [file, setFile] = useState(null)
  const textarea = useRef(null)
  const picker = useRef(null)
  const notify = (title, message) => dispatch(bannerShown({ title, message }))
  const { listening, start, stop } = useDictation({
    onText: (text) => dispatch(draftChanged(text)),
    onError: (message) => notify('Microphone', message),
  })
  const prompt = draft.trim()
  const excess = characterCount(prompt) - MAX_CHARS
  const ready = (prompt || file) && excess <= 0 && !pending && !loading

  useLayoutEffect(() => {
    const element = textarea.current
    element.style.height = 'auto'
    element.style.height = `${Math.min(element.scrollHeight, MAX_HEIGHT)}px`
  }, [draft])

  const removeFile = () => {
    setFile(null)
    picker.current.value = '' // lets the same file be chosen again
  }
  const attach = (chosen) => {
    if (!chosen) return
    if (chosen.size > MAX_FILE_MB * 1024 * 1024) {
      notify('File too large', `Files can be at most ${MAX_FILE_MB} MB.`)
      picker.current.value = ''
      return
    }
    setFile(chosen)
    dispatch(agentChanged('auto')) // only Auto reads attached files, now and in later questions
  }
  const submit = (event) => {
    event?.preventDefault()
    if (!ready) return
    if (listening) stop()
    dispatch(sendMessage({ prompt, file }))
    removeFile()
  }
  const onKeyDown = (event) => {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    submit()
  }

  return (
    <form onSubmit={submit} className="@container mx-auto w-full max-w-3xl shrink-0 px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:px-4">
      <div className="rounded-2xl border border-line bg-surface focus-within:border-muted">
        {file && <FilePreview key={`${file.name}-${file.lastModified}`} file={file} onRemove={removeFile} />}
        <textarea
          id="composer"
          ref={textarea}
          rows={1}
          value={draft}
          onChange={(event) => dispatch(draftChanged(event.target.value))}
          onKeyDown={onKeyDown}
          placeholder={listening ? 'Listening…' : 'Message Askora AI'}
          aria-label="Message"
          className="block w-full resize-none bg-transparent px-4 pt-3.5 pb-2 text-base outline-none placeholder:text-muted sm:text-[15px]"
        />
        <div className="flex items-center gap-1 p-2">
          {file ? (
            <span className="px-2 text-sm text-muted">Askora will read this file</span>
          ) : (
            <AgentPicker value={agent} onChange={(name) => dispatch(agentChanged(name))} />
          )}
          {excess > 0 && <span role="status" className="label ml-2 text-warn!">{excess} over the limit</span>}
          <input ref={picker} type="file" accept={ACCEPT} hidden aria-label="Attach a file" onChange={(event) => attach(event.target.files[0])} />
          <button type="button" className="icon-button ml-auto" aria-label="Attach a PDF or image" onClick={() => picker.current.click()}>
            <Paperclip className="size-4.5" />
          </button>
          <button
            type="button"
            className={`icon-button ${listening ? 'breathe text-cyan!' : ''}`}
            aria-label={listening ? 'Stop dictation' : 'Dictate'}
            aria-pressed={listening}
            onClick={() => (listening ? stop() : start(draft))}
          >
            <Mic className="size-4.5" />
          </button>
          {pending ? (
            <button type="button" className="icon-button bg-white! text-black!" aria-label="Stop" onClick={() => dispatch(stopTurn())}>
              <Square className="size-3.5 fill-current" />
            </button>
          ) : (
            <button type="submit" className="icon-button bg-white! text-black!" aria-label="Send" disabled={!ready}>
              <ArrowUp className="size-4.5" />
            </button>
          )}
        </div>
      </div>
    </form>
  )
}
