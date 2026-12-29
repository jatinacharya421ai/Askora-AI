const DEFAULT_TITLE = 'New Chat'

/** The same rule the server applies: first text, 60 characters, then an ellipsis. */
export function predictTitle(current, prompt) {
  const text = prompt.split(/\s+/).filter(Boolean).join(' ')
  if (current !== DEFAULT_TITLE || !text) return current
  const characters = [...text]
  return characters.length <= 60 ? text : `${characters.slice(0, 60).join('').trim()}…`
}

export const characterCount = (text) => [...text].length

export function fileSize(bytes) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export function shortDate(value) {
  return new Date(value).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

export const fileUrl = (attachment) => attachment.localUrl || attachment.url || `/api/files/${attachment.fileId}`

export const credits = (count) => `${count} credit${count === 1 ? '' : 's'}`
