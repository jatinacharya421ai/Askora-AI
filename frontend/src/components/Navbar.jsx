import { Menu, PanelRight } from 'lucide-react'
import { useDispatch, useSelector } from 'react-redux'
import { selectArtifact } from '../redux/message.slice.js'
import { artifactToggled, billingToggled, menuToggled } from '../redux/ui.slice.js'
import { credits } from '../utils/format.js'

const LOW = 10

export default function Navbar({ user }) {
  const dispatch = useDispatch()
  const count = useSelector((state) => state.messages.items.length)
  const title = useSelector(
    ({ conversations }) => conversations.items.find((item) => item._id === conversations.selectedId)?.title,
  )
  const artifact = useSelector(selectArtifact)
  const { artifactOpen, menuOpen } = useSelector((state) => state.ui)
  const total = Math.max(user.totalCredits, user.credits, 1)
  const low = user.credits <= LOW
  return (
    <header className="flex h-14 shrink-0 items-center gap-2 border-b border-line px-3 sm:px-4">
      <button
        type="button"
        className="icon-button md:hidden"
        aria-label="Open chats"
        aria-expanded={menuOpen}
        onClick={() => dispatch(menuToggled(true))}
      >
        <Menu className="size-5" />
      </button>
      <h1 className="min-w-0 truncate text-sm font-medium">{title ?? 'New Chat'}</h1>
      {count > 0 && <span className="label hidden shrink-0 sm:inline">{count} message{count === 1 ? '' : 's'}</span>}
      <div className="ml-auto flex shrink-0 items-center gap-1">
        {artifact && (
          <button
            type="button"
            className="icon-button"
            aria-label={artifactOpen ? 'Close project' : 'Open project'}
            aria-expanded={artifactOpen}
            onClick={() => dispatch(artifactToggled(!artifactOpen))}
          >
            <PanelRight className="size-5" />
          </button>
        )}
        <button
          type="button"
          className="flex min-h-9 items-center gap-3 rounded-lg px-3 hover:bg-raised"
          aria-label={`${credits(user.credits)} left${low ? ', running low' : ''}. Add credits`}
          onClick={() => dispatch(billingToggled(true))}
        >
          <span className="hidden h-1 w-16 overflow-hidden rounded-full bg-line sm:block" aria-hidden="true">
            <span
              className={`block h-full ${low ? 'bg-warn' : 'bg-cyan'}`}
              style={{ width: `${(user.credits / total) * 100}%` }}
            />
          </span>
          <span className={`label ${low ? 'text-warn!' : ''}`}>{credits(user.credits)}{low && ' · low'}</span>
        </button>
      </div>
    </header>
  )
}
