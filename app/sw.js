/**
 * Garde la page elle-même, pour que la version web s'ouvre sans réseau.
 * Les cartes ne passent pas ici : elles sont téléchargées et rangées par l'appli.
 */
const CACHE = 'topo-page'
const scope = self.registration.scope

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

// La page est déjà chargée quand ce script démarre : elle lui dit quels fichiers garder.
self.addEventListener('message', (event) => {
  const files = event.data?.files
  if (!Array.isArray(files)) return
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE)
      const mine = files.filter((url) => url.startsWith(scope))
      await Promise.allSettled(mine.map(async (url) => (await cache.match(url)) ?? cache.add(url)))
      // Les noms des fichiers compilés changent à chaque version : on ne garde que ceux de la version ouverte.
      const wanted = new Set(mine)
      for (const request of await cache.keys()) {
        if (request.url.startsWith(`${scope}assets/`) && !wanted.has(request.url)) await cache.delete(request)
      }
    })(),
  )
})

self.addEventListener('fetch', (event) => {
  const { request } = event
  if (request.method !== 'GET' || !request.url.startsWith(scope)) return
  event.respondWith(request.url.startsWith(`${scope}assets/`) ? cacheFirst(request) : networkFirst(request))
})

async function cacheFirst(request) {
  const kept = await caches.match(request)
  if (kept) return kept
  const answer = await fetch(request)
  if (answer.ok) await (await caches.open(CACHE)).put(request, answer.clone())
  return answer
}

async function networkFirst(request) {
  try {
    const answer = await fetch(request)
    if (answer.ok) await (await caches.open(CACHE)).put(request, answer.clone())
    return answer
  } catch (cause) {
    const kept = await caches.match(request, { ignoreSearch: request.mode === 'navigate' })
    if (kept) return kept
    throw cause
  }
}
