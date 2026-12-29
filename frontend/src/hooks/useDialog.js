import { useEffect, useRef } from 'react'

const FOCUSABLE = 'a[href], button:not(:disabled), textarea, input, select, iframe, [tabindex="0"]'

/** Keeps Tab inside the element, closes on Escape and gives focus back afterwards. */
export function useDialog(onClose, { active = true, escape = true } = {}) {
  const ref = useRef(null)
  const close = useRef(onClose)
  const canEscape = useRef(escape)
  useEffect(() => {
    close.current = onClose
    canEscape.current = escape
  })
  useEffect(() => {
    if (!active) return
    const before = document.activeElement
    const items = () => [...(ref.current?.querySelectorAll(FOCUSABLE) ?? [])].filter((item) => item.offsetParent)
    ;(ref.current?.querySelector('[data-autofocus]') ?? items()[0])?.focus()
    const onKey = (event) => {
      if (event.key === 'Escape' && canEscape.current) {
        event.stopPropagation()
        close.current()
      } else if (event.key === 'Tab') {
        const all = items()
        const edge = event.shiftKey ? all[0] : all.at(-1)
        if (document.activeElement !== edge && ref.current?.contains(document.activeElement)) return
        event.preventDefault()
        ;(event.shiftKey ? all.at(-1) : all[0])?.focus()
      }
    }
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      if (before?.isConnected) before.focus()
    }
  }, [active])
  return ref
}
