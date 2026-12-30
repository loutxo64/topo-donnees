/**
 * Seule porte de lecture du stockage R2 « topo-donnees », qui reste privé.
 *
 * Verrou de dépense : sur l'offre gratuite de Workers, Cloudflare arrête ce programme à 100 000 requêtes par jour.
 * Chaque requête lit R2 une fois au plus, soit 3,1 millions de lectures par mois au pire, pour 10 millions gratuites.
 * Ne jamais ouvrir le stockage au public autrement : ni domaine branché sur R2, ni adresse r2.dev.
 */
const HEADERS = { 'access-control-allow-origin': '*', 'x-content-type-options': 'nosniff' }
const refuse = (status, extra) => new Response(null, { status, headers: { ...HEADERS, ...extra } })

/** Clé demandée, ou null. Les noms en « _ » sont réservés aux scripts. */
function keyOf(pathname) {
  const key = pathname.slice(1)
  return /^[a-z0-9][a-z0-9._-]*(\/[a-z0-9][a-z0-9._-]*)*$/i.test(key) ? key : null
}

export default {
  async fetch(request, env, context) {
    if (request.method === 'OPTIONS') return refuse(204, { 'access-control-allow-methods': 'GET, HEAD', 'access-control-max-age': '86400' })
    if (request.method !== 'GET' && request.method !== 'HEAD') return refuse(405, { allow: 'GET, HEAD' })
    const url = new URL(request.url)
    const key = keyOf(url.pathname)
    if (!key) return refuse(404)

    // Avec les paramètres : l'appli y met la version, pour ne pas recevoir la copie d'une tuile remplacée depuis.
    const address = new Request(url)
    let response = await caches.default.match(address)
    let packed = false
    if (!response) {
      const object = await env.DONNEES.get(key)
      if (!object) {
        // Une tuile hors de la peinture est redemandée souvent : on garde aussi le « rien ici ».
        response = refuse(404, { 'cache-control': 'public, max-age=3600' })
      } else {
        const headers = new Headers(HEADERS)
        object.writeHttpMetadata(headers)
        headers.set('etag', object.httpEtag)
        // Rangé déjà compressé (données de terrain) : à transmettre tel quel, sans passer par la copie locale, qui le recompresserait.
        packed = object.httpMetadata?.contentEncoding === 'gzip'
        response = new Response(object.body, { headers, ...(packed && { encodeBody: 'manual' }) })
      }
      if (!packed) context.waitUntil(caches.default.put(address, response.clone()))
    }
    const etag = response.headers.get('etag')
    if (etag && request.headers.get('if-none-match')?.includes(etag.replace(/^W\//, ''))) {
      return new Response(null, { status: 304, headers: response.headers })
    }
    return request.method === 'HEAD' ? new Response(null, { status: response.status, headers: response.headers }) : response
  },
}
