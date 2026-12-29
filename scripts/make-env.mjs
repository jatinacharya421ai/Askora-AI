// Creates .env from .env.example, replacing each "generate" with a random secret.
import { randomBytes } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'

const root = new URL('../', import.meta.url)
const text = readFileSync(new URL('.env.example', root), 'utf8')
const filled = text.replace(/^(\w+)=generate$/gm, (_, name) => `${name}=${randomBytes(24).toString('hex')}`)
try {
  writeFileSync(new URL('.env', root), filled, { flag: 'wx', mode: 0o600 })
  console.log('Created .env. Open it and add your Firebase and Google AI values.')
} catch (error) {
  if (error.code !== 'EEXIST') throw error
  console.log('.env already exists, so nothing was changed.')
}
