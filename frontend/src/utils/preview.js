const find = (files, name) => files.find((file) => file.name === name)?.content

export const canPreview = (artifact) => Boolean(artifact?.files.some((file) => file.name === 'index.html'))

// Function replacements, so "$&" inside someone's code is not treated as a pattern.
const insertBefore = (html, tag, addition) => html.replace(tag, (match) => addition + match)

/** One HTML document with style.css and script.js inlined, for a sandboxed iframe. */
export function buildPreview(files) {
  const html = find(files, 'index.html') ?? ''
  const css = find(files, 'style.css')
  const js = find(files, 'script.js')
  const style = css ? `<style>${css.replace(/<\/style/gi, '<\\/style')}</style>` : ''
  const script = js ? `<script>${js.replace(/<\/script/gi, '<\\/script')}</script>` : ''
  const page = html
    .replace(/<link\b[^>]*href=["']?(?:\.\/)?style\.css["']?[^>]*>/gi, '')
    .replace(/<script\b[^>]*src=["']?(?:\.\/)?script\.js["']?[^>]*>\s*<\/script>/gi, '')
  if (/<\/head>/i.test(page) && /<\/body>/i.test(page)) {
    return insertBefore(insertBefore(page, /<\/head>/i, style), /<\/body>/i, script)
  }
  return `<!doctype html><html><head><meta charset="utf-8">${style}</head><body>${page}${script}</body></html>`
}

const LANGUAGES = {
  html: 'html', css: 'css', js: 'javascript', jsx: 'javascript', mjs: 'javascript', ts: 'typescript',
  tsx: 'typescript', json: 'javascript', md: 'markdown', py: 'python', java: 'java', go: 'go', rs: 'rust', c: 'c',
  cpp: 'cpp', cs: 'csharp', php: 'php', rb: 'ruby', sh: 'shell', sql: 'sql', xml: 'xml', yaml: 'yaml', yml: 'yaml',
}
export const languageOf = (name) => LANGUAGES[name.split('.').pop().toLowerCase()] ?? 'plaintext'
