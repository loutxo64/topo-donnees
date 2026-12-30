import assert from 'node:assert/strict'
import { test } from 'node:test'
import reader from './index.js'

const stored = { 'gouache/ete/13/1/2.webp': 'peinture' }
let reads = 0
const env = {
  DONNEES: {
    async get(key) {
      reads += 1
      if (!(key in stored)) return null
      return { body: stored[key], httpEtag: '"abc"', writeHttpMetadata: (headers) => headers.set('cache-control', 'public, max-age=86400') }
    },
  },
}
const cache = new Map()
globalThis.caches = { default: { match: async ({ url }) => cache.get(url)?.clone(), put: async ({ url }, response) => void cache.set(url, response) } }
const ask = (path, init) => reader.fetch(new Request(`https://x.fr${path}`, init), env, { waitUntil: (promise) => promise })

test('sert un fichier, puis sa copie sans relire R2', async () => {
  const first = await ask('/gouache/ete/13/1/2.webp')
  assert.equal(await first.text(), 'peinture')
  assert.equal(first.headers.get('access-control-allow-origin'), '*')
  assert.equal((await ask('/gouache/ete/13/1/2.webp')).status, 200)
  assert.equal(reads, 1)
  assert.equal((await ask('/gouache/ete/13/1/2.webp?v2')).status, 200)
  assert.equal(reads, 2, 'une nouvelle version relit le stockage')
  assert.equal((await ask('/gouache/ete/13/1/2.webp', { headers: { 'if-none-match': '"abc"' } })).status, 304)
  assert.equal((await ask('/gouache/ete/13/1/2.webp', { method: 'HEAD' })).status, 200)
})

test('refuse le reste', async () => {
  assert.equal((await ask('/absent.webp')).status, 404)
  assert.equal((await ask('/a', { method: 'PUT', body: 'x' })).status, 405)
  const before = reads
  for (const path of ['/', '/_compte/2026-12.json', '/a/_b', '/a//b', '/a/%2e%2e%2f_compte']) assert.equal((await ask(path)).status, 404, path)
  assert.equal(reads, before, 'une adresse interdite ne coûte aucune lecture')
})
