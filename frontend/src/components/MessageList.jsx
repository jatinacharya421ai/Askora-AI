import { useEffect, useRef } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { suggestionChosen } from '../redux/ui.slice.js'
import { AGENTS, ATTACHMENT_TIPS, SUGGESTIONS } from '../utils/agents.js'
import MessageBubble from './MessageBubble.jsx'

const NEAR_BOTTOM = 120

function Welcome({ user }) {
  const dispatch = useDispatch()
  const choose = (suggestion) => {
    dispatch(suggestionChosen(suggestion))
    document.getElementById('composer')?.focus()
  }
  const name = user.name?.split(' ')[0]
  return (
    <div className="mx-auto flex min-h-full max-w-2xl flex-col justify-center px-4 py-8">
      <h2 className="text-2xl font-semibold text-balance">{name ? `What are you working on, ${name}?` : 'What are you working on?'}</h2>
      <ul className="mt-6 border-b border-line">
        {SUGGESTIONS.map((suggestion) => {
          const { icon: Icon, label } = AGENTS[suggestion.agent]
          return (
            <li key={suggestion.agent} className="border-t border-line">
              <button
                type="button"
                className="flex min-h-12 w-full items-center gap-4 py-2 text-left text-sm text-muted hover:text-white"
                onClick={() => choose(suggestion)}
              >
                <span className="label flex w-20 shrink-0 items-center gap-2"><Icon className="size-4" aria-hidden="true" />{label}</span>
                {suggestion.text}
              </button>
            </li>
          )
        })}
      </ul>
      <ul className="mt-5 space-y-2 text-sm text-muted">
        {ATTACHMENT_TIPS.map(({ icon: Icon, text }) => (
          <li key={text} className="flex items-center gap-3"><Icon className="size-4 shrink-0" aria-hidden="true" />{text}</li>
        ))}
      </ul>
    </div>
  )
}

export default function MessageList({ user }) {
  const { items, loading } = useSelector((state) => state.messages)
  const scroller = useRef(null)
  const content = useRef(null)
  const follow = useRef(true)
  const lastTop = useRef(0)
  const newest = items.at(-1)?._id

  // A new turn always scrolls down. After that, follow only a reader who is at the bottom.
  // Watching the size also covers pictures and code that finish loading later.
  useEffect(() => {
    follow.current = true
    if (!content.current) return
    const observer = new ResizeObserver(() => {
      if (follow.current) scroller.current.scrollTop = scroller.current.scrollHeight
    })
    observer.observe(content.current)
    return () => observer.disconnect()
  }, [items.length])

  const onScroll = ({ currentTarget: el }) => {
    // Only an upward scroll means the reader left. Content growing below does not.
    if (el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_BOTTOM) follow.current = true
    else if (el.scrollTop < lastTop.current) follow.current = false
    lastTop.current = el.scrollTop
  }
  return (
    <div ref={scroller} onScroll={onScroll} className="min-h-0 flex-1 overflow-y-auto">
      {loading && <p role="status" className="breathe p-8 text-center text-sm text-muted">Opening chat…</p>}
      {!loading && items.length === 0 && <Welcome user={user} />}
      {items.length > 0 && (
        <div ref={content} className="mx-auto max-w-3xl space-y-8 px-4 py-6">
          {items.map((message, index) => (
            // The last ID changes when the server confirms it, so the position is the stable key.
            <MessageBubble key={index} message={message} latest={message._id === newest} />
          ))}
        </div>
      )}
    </div>
  )
}
