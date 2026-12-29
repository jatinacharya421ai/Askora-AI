import Editor from '@monaco-editor/react'
import { Check, Copy, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useDispatch } from 'react-redux'
import { useCopy } from '../hooks/useCopy.js'
import { useDialog } from '../hooks/useDialog.js'
import { useMediaQuery } from '../hooks/useMediaQuery.js'
import { artifactToggled } from '../redux/ui.slice.js'
import '../utils/monaco.js'
import { buildPreview, canPreview, languageOf } from '../utils/preview.js'

const PREVIEW = 'preview:'
const OPTIONS = {
  readOnly: true, wordWrap: 'on', lineNumbers: 'on', minimap: { enabled: false }, fontSize: 13,
  scrollBeyondLastLine: false, padding: { top: 12 }, automaticLayout: true,
}

export default function ArtifactPanel({ artifact }) {
  const dispatch = useDispatch()
  const wide = useMediaQuery('(min-width: 1024px)')
  const close = () => dispatch(artifactToggled(false))
  const ref = useDialog(close, { active: !wide })
  const [copied, copy] = useCopy()
  const previewable = canPreview(artifact)
  const [tab, setTab] = useState(previewable ? PREVIEW : artifact.files[0].name)
  const page = useMemo(() => (previewable ? buildPreview(artifact.files) : ''), [artifact, previewable])
  const file = artifact.files.find((item) => item.name === tab)
  const tabs = [...(previewable ? [[PREVIEW, 'Preview']] : []), ...artifact.files.map(({ name }) => [name, name])]
  return (
    <>
      {!wide && <div className="fixed inset-0 z-30 bg-black/70" onClick={close} />}
      <section
        ref={ref}
        role={wide ? undefined : 'dialog'}
        aria-modal={!wide || undefined}
        aria-label="Project"
        className={`flex flex-col border-line bg-surface ${
          wide ? 'w-[46%] max-w-3xl shrink-0 border-l' : 'fixed inset-x-0 bottom-0 z-40 h-[88dvh] rounded-t-2xl border-t'
        }`}
      >
        <header className="flex h-14 shrink-0 items-center gap-2 border-b border-line px-4">
          <h2 className="min-w-0 flex-1 truncate text-sm font-medium">{artifact.title}</h2>
          {file && (
            <button type="button" className="icon-button" aria-label={copied ? 'Copied' : `Copy ${file.name}`} onClick={() => copy(file.content)}>
              {copied ? <Check className="size-4 text-cyan" /> : <Copy className="size-4" />}
            </button>
          )}
          <button type="button" className="icon-button" aria-label="Close project" onClick={close}><X className="size-5" /></button>
        </header>
        <div role="group" aria-label="Files" className="flex shrink-0 overflow-x-auto border-b border-line px-2">
          {tabs.map(([id, label]) => (
            <button
              key={id}
              type="button"
              aria-pressed={tab === id}
              onClick={() => setTab(id)}
              className={`h-10 shrink-0 border-b-2 px-3 font-mono text-xs ${tab === id ? 'border-cyan text-white' : 'border-transparent text-muted hover:text-white'}`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="min-h-0 flex-1">
          {file ? (
            <Editor
              path={`${artifact.id}/${file.name}`}
              value={file.content}
              language={languageOf(file.name)}
              theme="vs-dark"
              options={OPTIONS}
              loading={<p className="text-sm text-muted">Opening file…</p>}
            />
          ) : (
            <iframe title="Project preview" sandbox="allow-scripts" srcDoc={page} className="h-full w-full bg-white" />
          )}
        </div>
      </section>
    </>
  )
}
