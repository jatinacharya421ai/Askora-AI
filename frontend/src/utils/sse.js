/** Splits a byte stream into {event, data}. Handles split UTF-8 and split frames. */
export function createEventParser(onEvent) {
  const decoder = new TextDecoder()
  let buffer = ''
  const drain = () => {
    let end
    while ((end = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      let event = 'message'
      let data = ''
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) data += line.slice(5).trimStart()
      }
      if (data) onEvent(event, JSON.parse(data))
    }
  }
  return {
    push(bytes) {
      buffer += decoder.decode(bytes, { stream: true })
      drain()
    },
  }
}
