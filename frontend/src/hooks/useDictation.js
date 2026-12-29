import { useEffect, useRef, useState } from 'react'

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition
const DENIED = new Set(['not-allowed', 'service-not-allowed'])

/** Continuous en-IN dictation. Interim words replace each other until they are final. */
export function useDictation({ onText, onError }) {
  const session = useRef(null)
  const [listening, setListening] = useState(false)
  useEffect(() => () => session.current?.abort(), [])

  const stop = () => session.current?.stop()
  const start = (draft) => {
    if (!Recognition) {
      onError('Dictation is not available in this browser. Try Chrome or Edge.')
      return
    }
    const recognition = new Recognition()
    recognition.lang = 'en-IN'
    recognition.continuous = true
    recognition.interimResults = true
    const prefix = draft.trim() ? `${draft.trimEnd()} ` : ''
    recognition.onresult = (event) => {
      onText(prefix + Array.from(event.results, (result) => result[0].transcript).join(''))
    }
    recognition.onerror = (event) => {
      if (DENIED.has(event.error)) onError('Allow microphone access in your browser to dictate.')
      else if (event.error !== 'aborted' && event.error !== 'no-speech') onError('Dictation stopped. Please try again.')
    }
    recognition.onend = () => {
      session.current = null
      setListening(false)
    }
    session.current = recognition
    recognition.start()
    setListening(true)
  }
  return { listening, start, stop }
}
