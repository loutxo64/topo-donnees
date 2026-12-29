/** Remplace celui de l'ancienne version : il vide ses fichiers gardés, puis se retire. */
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) =>
  event.waitUntil(
    (async () => {
      await caches.delete('topo-page')
      await self.registration.unregister()
    })(),
  ),
)
