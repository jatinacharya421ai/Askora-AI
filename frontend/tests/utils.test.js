import assert from 'node:assert/strict'
import { test } from 'node:test'
import { remarkCitations } from '../src/utils/citations.js'
import { characterCount, predictTitle } from '../src/utils/format.js'
import { buildPreview, canPreview } from '../src/utils/preview.js'
import { createEventParser } from '../src/utils/sse.js'

test('the stream parser survives any split, including inside a character', () => {
  const wire = 'event: token\ndata: {"text":"₹ नमस्ते 🙂\\n\\n"}\n\nevent: done\ndata: {"credits":49}\n\n'
  const bytes = new TextEncoder().encode(wire)
  for (const size of [1, 2, 3, 7, bytes.length]) {
    const events = []
    const parser = createEventParser((event, data) => events.push([event, data]))
    for (let i = 0; i < bytes.length; i += size) parser.push(bytes.slice(i, i + size))
    assert.deepEqual(events, [['token', { text: '₹ नमस्ते 🙂\n\n' }], ['done', { credits: 49 }]])
  }
})

test('an incomplete final frame is not reported', () => {
  const events = []
  createEventParser((event) => events.push(event)).push(new TextEncoder().encode('event: done\ndata: {}\n'))
  assert.deepEqual(events, [])
})

test('titles follow the server rule', () => {
  assert.equal(predictTitle('New Chat', ' a \n b '), 'a b')
  assert.equal(predictTitle('New Chat', '  '), 'New Chat')
  assert.equal(predictTitle('Mine', 'other'), 'Mine')
  assert.equal(predictTitle('New Chat', '🙂'.repeat(60)), '🙂'.repeat(60))
  assert.equal(predictTitle('New Chat', '🙂'.repeat(61)), `${'🙂'.repeat(60)}…`)
  assert.equal(characterCount('🙂a'), 2)
})

test('the preview inlines exact names and keeps code intact', () => {
  const page = buildPreview([
    { name: 'index.html', content: '<html><head><link rel="stylesheet" href="style.css"></head><body>x<script src="./script.js"></script></body></html>' },
    { name: 'style.css', content: 'a{content:"$&"}' },
    { name: 'script.js', content: 'const s = "</script>$1"' },
  ])
  assert.ok(page.includes('<style>a{content:"$&"}</style></head>'))
  assert.ok(page.includes('<script>const s = "<\\/script>$1"</script></body>'))
  assert.ok(!page.includes('href="style.css"') && !page.includes('src='))
  assert.match(buildPreview([{ name: 'index.html', content: '<p>1</p>' }]), /<body><p>1<\/p><\/body>/)
  assert.equal(canPreview({ files: [{ name: 'src/index.html' }] }), false)
})

test('citations link only to real sources, outside code and links', () => {
  const text = (value) => ({ type: 'text', value })
  const tree = {
    type: 'root',
    children: [
      { type: 'paragraph', children: [text('Yes [1], no [9].'), { type: 'inlineCode', value: 'a[1]' }] },
      { type: 'link', url: 'x', children: [text('[1]')] },
    ],
  }
  remarkCitations({ sources: [{ url: 'https://s' }] })(tree)
  const [paragraph, link] = tree.children
  assert.deepEqual(paragraph.children.map((n) => n.type), ['text', 'link', 'text', 'text', 'text', 'inlineCode'])
  assert.equal(paragraph.children[1].url, 'https://s')
  assert.deepEqual(link.children, [text('[1]')])
})

test('grouped citations become one link each', () => {
  const links = (value) => {
    const tree = { type: 'paragraph', children: [{ type: 'text', value }] }
    remarkCitations({ sources: [{ url: 'https://a' }, { url: 'https://b' }] })(tree)
    return tree.children.filter((node) => node.type === 'link').map((node) => node.url)
  }
  assert.deepEqual(links('Found [1, 2].'), ['https://a', 'https://b'])
  assert.deepEqual(links('A range [1, 9].'), [])
})
