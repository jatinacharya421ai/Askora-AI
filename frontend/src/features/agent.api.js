import { createEventParser } from '../utils/sse.js'

export class TurnError extends Error {
  constructor({ status, code, title, message, credits }) {
    super(message || 'Please try again.')
    this.status = status
    this.code = code
    this.title = title || 'Something went wrong'
    this.credits = credits
  }
}

const offline = () => new TurnError({ title: 'Connection lost', message: 'Check your internet and try again.' })

async function httpError(response) {
  const body = await response.json().catch(() => ({}))
  return new TurnError({ ...body, status: response.status, message: body.message })
}

/** Send one turn. onEvent sees every event; a logical error is thrown. */
export async function sendTurn({ conversationId, prompt, agent, file, signal, onEvent }) {
  const form = new FormData()
  form.append('conversationId', conversationId)
  form.append('prompt', prompt)
  form.append('agent', agent)
  if (file) form.append('file', file)

  let response
  try {
    response = await fetch('/api/agent/chat', {
      method: 'POST',
      body: form,
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest' },
      signal,
    })
  } catch (error) {
    throw error.name === 'AbortError' ? error : offline()
  }
  if (!response.ok) throw await httpError(response)

  let finished = false
  const parser = createEventParser((event, data) => {
    if (event === 'error') throw new TurnError(data)
    if (event === 'done') finished = true
    onEvent(event, data)
  })
  const reader = response.body.getReader()
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      parser.push(value)
    }
  } catch (error) {
    if (error.name === 'AbortError' || error instanceof TurnError) throw error
    throw offline()
  }
  if (!finished) {
    throw new TurnError({ title: 'The answer stopped early', message: 'Reload to see whether it was saved.' })
  }
}
