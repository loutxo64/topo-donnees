/**
 * Lance la publication du bulletin avalanche à l'heure. GitHub retarde ses propres passages de plusieurs heures,
 * alors que le bulletin paraît vers 16 h et que celui de la veille expire à 18 h.
 *
 * GITHUB_TOKEN : clé GitHub limitée au dépôt topo-donnees, droit « Actions » en écriture. Rangée chez Cloudflare, jamais ici.
 */
const PUBLICATION = 'https://api.github.com/repos/loutxo64/topo-donnees/actions/workflows/avalanche.yml/dispatches'

/** Cloudflare compte en temps universel : l'heure de France décide, été comme hiver. */
const hourInFrance = (time) => Number(new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Paris', hour: '2-digit', hourCycle: 'h23' }).format(time))

export default {
  async scheduled(event, env) {
    const hour = hourInFrance(event.scheduledTime)
    if (hour < 16 || hour > 18) return
    if (!env.GITHUB_TOKEN) throw new Error('Clé GitHub absente')
    const answer = await fetch(PUBLICATION, {
      method: 'POST',
      headers: {
        accept: 'application/vnd.github+json',
        authorization: `Bearer ${env.GITHUB_TOKEN}`,
        'user-agent': 'topo-declencheur',
        'x-github-api-version': '2022-11-28',
      },
      // « planifie » : fraicheur.py arrête le passage si le bulletin du soir est déjà en ligne.
      body: JSON.stringify({ ref: 'main', inputs: { planifie: 'true' } }),
    })
    if (!answer.ok) throw new Error(`GitHub a répondu ${answer.status}`)
  },
}
