import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import worker from './index.js'

const real = globalThis.fetch
afterEach(() => (globalThis.fetch = real))

function run(time, status = 204, env = { GITHUB_TOKEN: 'essai' }) {
  const calls = []
  globalThis.fetch = async (url, options) => (calls.push({ url, ...options }), new Response(null, { status }))
  return worker.scheduled({ scheduledTime: Date.parse(time) }, env).then(() => calls)
}

test('lance la publication de 16 h à 18 h 50 en France, hiver comme été', async () => {
  for (const time of ['2027-01-05T15:05:00Z', '2027-01-05T17:50:00Z', '2027-05-05T14:05:00Z', '2027-05-05T16:50:00Z']) {
    const [call] = await run(time)
    assert.equal(call.method, 'POST')
    assert.equal(call.headers.authorization, 'Bearer essai')
    assert.deepEqual(JSON.parse(call.body), { ref: 'main', inputs: { planifie: 'true' } })
  }
})

test('ne fait rien en dehors', async () => {
  for (const time of ['2027-01-05T14:50:00Z', '2027-05-05T17:05:00Z']) assert.equal((await run(time)).length, 0)
})

test('un refus de GitHub ou une clé absente se voit', async () => {
  await assert.rejects(run('2027-01-05T15:05:00Z', 401), /401/)
  await assert.rejects(run('2027-01-05T15:05:00Z', 204, {}), /absente/)
})
