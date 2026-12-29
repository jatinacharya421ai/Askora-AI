import { CreditCard, LogOut, PanelLeft, SquarePen, Trash2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { loadConversations, newChat, openConversation, removeConversation, signOut } from '../features/actions.js'
import { useDialog } from '../hooks/useDialog.js'
import { useMediaQuery } from '../hooks/useMediaQuery.js'
import { billingToggled, menuToggled, railToggled } from '../redux/ui.slice.js'
import ConfirmDialog from './ConfirmDialog.jsx'
import Mark from './Mark.jsx'

function Avatar({ user }) {
  const [failed, setFailed] = useState(false)
  if (user.avatar && !failed) {
    return (
      <img
        src={user.avatar}
        alt=""
        referrerPolicy="no-referrer"
        className="size-8 shrink-0 rounded-full"
        onError={() => setFailed(true)}
      />
    )
  }
  const initial = (user.name || user.email || '?')[0].toUpperCase()
  return <span className="grid size-8 shrink-0 place-items-center rounded-full bg-line text-sm font-semibold">{initial}</span>
}

export default function Sidebar({ user }) {
  const dispatch = useDispatch()
  const { items, selectedId } = useSelector((state) => state.conversations)
  const busy = useSelector(({ messages }) => messages.loading || messages.pending)
  const { menuOpen, railCollapsed } = useSelector((state) => state.ui)
  const desktop = useMediaQuery('(min-width: 768px)')
  const [target, setTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const overlay = menuOpen && !desktop
  const ref = useDialog(() => dispatch(menuToggled(false)), { active: overlay && !target })
  const compact = desktop && railCollapsed

  useEffect(() => {
    dispatch(loadConversations())
  }, [dispatch])

  const confirmDelete = async () => {
    setDeleting(true)
    await dispatch(removeConversation(target._id))
    setDeleting(false)
    setTarget(null)
  }
  const startNew = () => {
    dispatch(newChat())
    document.getElementById('composer')?.focus()
  }
  if (!desktop && !menuOpen) return null

  const row = `flex min-h-10 w-full items-center gap-3 rounded-lg px-2.5 text-sm hover:bg-raised disabled:opacity-45 ${compact ? 'justify-center' : ''}`
  return (
    <>
      {overlay && <div className="fixed inset-0 z-30 bg-black/70" onClick={() => dispatch(menuToggled(false))} />}
      <aside
        ref={ref}
        role={overlay ? 'dialog' : undefined}
        aria-modal={overlay || undefined}
        aria-label="Chats"
        className={`flex shrink-0 flex-col border-r border-line bg-surface ${
          desktop ? (compact ? 'w-15' : 'w-68') : 'fixed inset-y-0 left-0 z-40 w-[min(18rem,86vw)]'
        }`}
      >
        <div className={`flex h-14 items-center px-3 ${compact ? 'justify-center' : 'justify-between'}`}>
          {!compact && <span className="flex items-center gap-2.5 font-semibold"><Mark className="size-6" />Askora AI</span>}
          <button
            type="button"
            className="icon-button"
            aria-label={overlay ? 'Close chats' : compact ? 'Expand sidebar' : 'Collapse sidebar'}
            onClick={() => dispatch(overlay ? menuToggled(false) : railToggled())}
          >
            {overlay ? <X className="size-5" /> : <PanelLeft className="size-5" />}
          </button>
        </div>
        <div className="px-2">
          <button type="button" className={row} onClick={startNew} disabled={busy} aria-label="New chat" title="New chat">
            <SquarePen className="size-4 shrink-0" />{!compact && 'New chat'}
          </button>
        </div>
        <nav aria-label="Previous chats" className="mt-3 min-h-0 flex-1 overflow-y-auto px-2">
          {!compact && items.length === 0 && <p className="px-2.5 text-sm text-muted">Your chats will appear here.</p>}
          {!compact && (
            <ul className="space-y-0.5">
              {items.map((item) => {
                const selected = item._id === selectedId
                return (
                  <li key={item._id} className={`group flex items-center rounded-lg ${selected ? 'bg-raised' : 'hover:bg-raised/60'}`}>
                    <button
                      type="button"
                      className="min-h-10 min-w-0 flex-1 truncate px-2.5 text-left text-sm disabled:opacity-45"
                      aria-current={selected || undefined}
                      disabled={busy}
                      title={item.title}
                      onClick={() => dispatch(openConversation(item._id))}
                    >
                      {item.title}
                    </button>
                    <button
                      type="button"
                      className="icon-button shrink-0 focus-visible:opacity-100 md:opacity-0 md:group-focus-within:opacity-100 md:group-hover:opacity-100"
                      aria-label={`Delete ${item.title}`}
                      disabled={busy}
                      onClick={() => setTarget(item)}
                    >
                      <Trash2 className="size-4" />
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </nav>
        <div className="border-t border-line p-2">
          <button type="button" className={row} onClick={() => dispatch(billingToggled(true))} aria-label="Plans and credits" title="Plans and credits">
            <CreditCard className="size-4 shrink-0" />{!compact && 'Plans and credits'}
          </button>
          <button type="button" className={row} onClick={() => dispatch(signOut())} aria-label="Sign out" title="Sign out">
            <LogOut className="size-4 shrink-0" />{!compact && 'Sign out'}
          </button>
          <div className={`mt-1 flex items-center gap-3 p-2 ${compact ? 'justify-center' : ''}`}>
            <Avatar user={user} />
            {!compact && (
              <div className="min-w-0">
                <p className="truncate text-sm">{user.name || user.email}</p>
                <p className="label capitalize">{user.plan} plan</p>
              </div>
            )}
          </div>
        </div>
      </aside>
      {target && (
        <ConfirmDialog
          title="Delete this chat?"
          action="Delete"
          busyLabel="Deleting…"
          busy={deleting}
          onConfirm={confirmDelete}
          onClose={() => setTarget(null)}
        >
          “{target.title}” and its files will be deleted for good.
        </ConfirmDialog>
      )}
    </>
  )
}
