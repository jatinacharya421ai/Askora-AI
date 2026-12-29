/** Remark plugin: turn [1] or [1, 2] in ordinary text into links to those sources. Code is left alone. */
export function remarkCitations({ sources = [] } = {}) {
  const ungroup = (group, list) => {
    const numbers = list.split(',').map(Number)
    return numbers.every((number) => sources[number - 1]) ? numbers.map((number) => `[${number}]`).join(' ') : group
  }
  const split = (value) =>
    value.replace(/\[(\d{1,2}(?:, ?\d{1,2})+)\]/g, ungroup).split(/(\[\d{1,2}\])/).filter(Boolean).map((part) => {
      const url = sources[Number(/^\[(\d+)\]$/.exec(part)?.[1]) - 1]?.url
      const text = { type: 'text', value: part }
      return url ? { type: 'link', url, children: [text] } : text
    })
  const walk = (node) => {
    if (!node.children || node.type === 'link') return
    node.children = node.children.flatMap((child) => {
      if (child.type === 'text') return split(child.value)
      walk(child)
      return [child]
    })
  }
  return walk
}
