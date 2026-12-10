import type { GlossaryEntry, ProviderNetworkCoverageResponse, Station, StationsResponse } from '#shared/types/api'
import type { QueryCatalog } from '~/utils/query-catalog'
import type { ListedStation } from '~/utils/query-planner'
import { API_ANSWER, API_FETCH } from '~/utils/api-answer'
import { catalogOf, datasetsOf, networkKey } from '~/utils/query-catalog'
import { mergeStations } from '~/utils/query-tables'

// What the Query page can name, read from the requests the app makes anyway (GH-4554): the networks of `GET /api/providers`
// (shared with every other page by its key), the datasets and parameters of a network from `GET /api/coverage`, with the units and
// the words of `GET /api/glossary`, and the station list of a network and dataset from `GET /api/stations` with `all`. Each is asked
// for the first time something needs it and kept for the visit: the coverage of a network when a query or the table browser names
// it, a list when a condition or the stations table needs it.

const coverageAsked = new Map<string, Promise<void>>()
const listsAsked = new Map<string, Promise<Station[]>>()
const listsHeld = new Map<string, Station[]>()
let glossaryAsked: Promise<readonly GlossaryEntry[]> | null = null

/** The glossary, once for the visit: it is only for the units and the words of a parameter, so a page without it has them without */
function glossary(): Promise<readonly GlossaryEntry[]> {
  glossaryAsked ??= $fetch<GlossaryEntry[]>('/api/glossary', API_ANSWER).catch(() => [])
  return glossaryAsked
}

export function useQueryCatalog() {
  const { data: providers, status } = useProviders()
  const catalog = ref<QueryCatalog>({})
  /** Bumped when a list arrives, for what reads `stationsOf` */
  const listsVersion = ref(0)

  watch(providers, (answer) => {
    // the datasets that were read stay where the networks are the same
    const next = catalogOf(answer?.providers)
    for (const [key, network] of Object.entries(next))
      network.datasets = catalog.value[key]?.datasets ?? null
    catalog.value = next
  }, { immediate: true })

  /** Reads the datasets of a network, once; a failure is forgotten, so that the next ask tries again */
  function ensureCoverage(key: string): Promise<void> {
    const network = catalog.value[key]
    if (!network || network.datasets)
      return Promise.resolve()
    let asked = coverageAsked.get(key)
    if (!asked) {
      asked = (async () => {
        const [coverage, entries] = await Promise.all([
          $fetch<ProviderNetworkCoverageResponse>('/api/coverage', { query: { provider: network.provider, network: network.network }, ...API_FETCH }),
          glossary(),
        ])
        const current = catalog.value[key]
        if (current)
          current.datasets = datasetsOf(coverage, entries)
        catalog.value = { ...catalog.value }
      })()
      asked.catch(() => coverageAsked.delete(key))
      coverageAsked.set(key, asked)
    }
    return asked
  }

  /** The list of a network's dataset, read once */
  function ensureList(key: string, dataset: string): Promise<Station[]> {
    const network = catalog.value[key]
    if (!network)
      return Promise.resolve([])
    const id = `${key}|${dataset}`
    let asked = listsAsked.get(id)
    if (!asked) {
      asked = $fetch<StationsResponse>('/api/stations', { query: { provider: network.provider, network: network.network, parameters: dataset, all: true }, ...API_FETCH })
        .then((answer) => {
          const stations = answer.stations ?? []
          listsHeld.set(id, stations)
          listsVersion.value++
          return stations
        })
      asked.catch(() => listsAsked.delete(id))
      listsAsked.set(id, asked)
    }
    return asked
  }

  /** The lists of a network's datasets, read and merged: a station of two is once */
  async function ensureStations(key: string, datasets: readonly string[]): Promise<Station[]> {
    return mergeStations(await Promise.all(datasets.map(dataset => ensureList(key, dataset))))
  }

  /** The stations of the lists of these datasets of a network, all of which must be in hand (for the suggestions); the lists of other datasets are no part of it */
  function stationsOf(key: string, datasets: readonly string[]): readonly ListedStation[] | undefined {
    void listsVersion.value
    const held = datasets.map(dataset => listsHeld.get(`${key}|${dataset}`))
    if (!datasets.length || held.some(list => !list))
      return undefined
    return held.length === 1 ? held[0] : mergeStations(held as Station[][])
  }

  return { catalog, providersStatus: status, ensureCoverage, ensureStations, stationsOf, keyOf: networkKey }
}

/** Forgets what was read, for the tests: the lists and the coverages are kept for the visit, which a test is not */
export function forgetQueryCaches() {
  coverageAsked.clear()
  listsAsked.clear()
  listsHeld.clear()
  glossaryAsked = null
}
