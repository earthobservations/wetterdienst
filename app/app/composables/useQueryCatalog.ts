import type { GlossaryEntry, GlossaryResponse, ProviderNetworkCoverageAnswer, Station, StationsResponse } from '#shared/types/api'
import type { QueryCatalog } from '~/utils/query-catalog'
import type { Suggestions } from '~/utils/query-completion'
import type { ListedStation } from '~/utils/query-planner'
import { API_FETCH } from '~/utils/api-answer'
import { describeFetchError } from '~/utils/api-error'
import { createLimiter } from '~/utils/limiter'
import { catalogOf, datasetsOf, networkKey } from '~/utils/query-catalog'
import { mergeStations } from '~/utils/query-tables'
import { withinDeadline } from '~/utils/within-deadline'

// What the Query page can name, read from the requests the app makes anyway (GH-4554): the networks of `GET /api/providers`
// (shared with every other page by its key), the datasets and parameters of a network from `GET /api/coverage`, with the units and
// the words of `GET /api/glossary`, and the station list of a network and dataset from `GET /api/stations` with `all`. Each is asked
// for the first time something needs it and kept for the visit: the coverage of a network when a query or the table browser names
// it, a list when a condition or the stations table needs it. What is kept is a promise, so each read is given up after
// `CATALOGUE_TIMEOUT_MS`: one that never settled would hold everything that asked for it until a reload (GH-5050).

/** The answers, not what a caller made of them: every catalogue is filled from them (GH-5006) */
const coverageAsked = new Map<string, Promise<ProviderNetworkCoverageAnswer>>()
const listsAsked = new Map<string, Promise<Station[]>>()
const listsHeld = new Map<string, Station[]>()
/** Bumped when a list arrives, for what reads `stationsOf`: module-level like `listsHeld`, so a list read through one instance moves them all (GH-4704) */
const listsVersion = ref(0)
/** When what the suggestions asked for last failed, by what it was (`coverage|key`, `stations|key|dataset`), so that the next keystroke does not ask again (GH-4703) */
const needsFailed = new Map<string, number>()
/** How long the suggestions leave a failed read alone; a run of the query, which always asks, and Ctrl+Space, which is asked for, do not wait */
export const SUGGESTION_RETRY_MS = 30_000
let glossaryAsked: Promise<readonly GlossaryEntry[]> | null = null

/**
 * How many coverages and station lists the catalogue asks for at once (GH-4938). A query that names several networks, or a network with
 * many datasets, asked for all of them together, and the lists are the large reads (`all`, thousands of stations). The lists count against
 * the server's cap on a client's requests under way (12) and, with the coverages, take places of the backend's own (20, for everyone), so
 * more than a few at once are refused with a 429 (the lists) or a 503 where they would have been served a moment later. The limit is
 * module-level, like what is asked for, so it holds across callers.
 */
export const CATALOG_REQUESTS_AT_ONCE = 4
const catalogRequests = createLimiter(CATALOG_REQUESTS_AT_ONCE)

/** The list of providers could not be read: what the request said, in the words of the server or the browser (GH-4721) */
export class ProvidersUnavailableError extends Error {}

/** The glossary, once for the visit: it is only for the units and the words of a parameter, so a page without it has them without */
function glossary(): Promise<readonly GlossaryEntry[]> {
  // a read that failed is not kept: the next network opened, and a Retry, asks again
  glossaryAsked ??= withinDeadline(signal => $fetch<GlossaryResponse>('/api/glossary', { ...API_FETCH, signal })).then(answer => answer.parameters).catch(() => {
    glossaryAsked = null
    return []
  })
  return glossaryAsked
}

export function useQueryCatalog() {
  const { data: providers, status, error, refresh } = useProviders()
  const catalog = ref<QueryCatalog>({})

  /**
   * Whether the networks are there, are on their way or could not be read (GH-4866): a list that could not be read is no list with nothing in it, which the tables
   * would tell as "Nothing matches". `reloadProviders` asks again, as the reader's Retry does.
   */
  const providersState = computed<'ready' | 'loading' | 'failed'>(() => {
    if (providers.value)
      return 'ready'
    return status.value === 'error' ? 'failed' : 'loading'
  })
  const reloadProviders = () => refresh()
  /** The networks whose datasets could not be read, by key: their note says so, with a Retry, and not that they are loading for ever */
  const failedCoverage = ref<Record<string, true>>({})

  let applied: typeof providers.value
  function applyProviders(answer: typeof providers.value) {
    if (answer && answer === applied)
      return
    applied = answer
    // the datasets that were read stay where the networks are the same
    const next = catalogOf(answer?.providers)
    for (const [key, network] of Object.entries(next))
      network.datasets = catalog.value[key]?.datasets ?? null
    catalog.value = next
  }
  watch(providers, applyProviders, { immediate: true })

  /**
   * Waits for the list of providers, which the catalogue is made from (GH-4721): a query is read against the networks in it, so one
   * that is run before it has come would be refused for naming a provider that is none. Where the request failed (or has not been
   * made) it is made again, which is the reader's Run asking once more; a failure is a {@link ProvidersUnavailableError}.
   */
  async function ensureProviders(): Promise<void> {
    if (status.value === 'error' || status.value === 'idle') {
      await refresh()
    }
    else if (status.value === 'pending') {
      await new Promise<void>((resolve) => {
        const stop = watch(status, (value) => {
          if (value !== 'pending') {
            stop()
            resolve()
          }
        }, { flush: 'sync' })
      })
    }
    // a request that was reset meanwhile (the key purged) has not failed: it is asked for again
    if (status.value === 'idle')
      await refresh()
    // no reason where nothing said one: the page words it, as it does where the wait was given up, whose error is the browser's own words (GH-5050)
    if (status.value === 'error' || !providers.value) {
      const gaveUp = (error.value?.cause as { name?: string } | undefined)?.name === 'TimeoutError'
      throw new ProvidersUnavailableError(error.value && !gaveUp ? describeFetchError(error.value) : '')
    }
    // the watcher has its turn after this one: the catalogue is made here, so that the run reads it
    applyProviders(providers.value)
  }

  /** Reads the datasets of a network, once; a failure is forgotten, so that the next ask tries again */
  function ensureCoverage(key: string): Promise<void> {
    const network = catalog.value[key]
    if (!network || network.datasets)
      return Promise.resolve()
    // asked again (the Retry, or the network opened once more): the note that it failed goes
    if (failedCoverage.value[key]) {
      const { [key]: _, ...rest } = failedCoverage.value
      failedCoverage.value = rest
    }
    let asked = coverageAsked.get(key)
    if (!asked) {
      asked = catalogRequests(() => withinDeadline(signal => $fetch<ProviderNetworkCoverageAnswer>('/api/coverage', { query: { provider: network.provider, network: network.network }, ...API_FETCH, signal })))
      asked.catch(() => coverageAsked.delete(key))
      coverageAsked.set(key, asked)
    }
    // the glossary is asked for beside the coverage, not after it
    const read = Promise.all([asked, glossary()]).then(([coverage, entries]) => {
      const current = catalog.value[key]
      if (current)
        current.datasets = datasetsOf(coverage.resolutions, entries)
      catalog.value = { ...catalog.value }
    })
    // for each catalogue that asked, also where the request is another's, which was made before this one
    read.catch(() => {
      failedCoverage.value = { ...failedCoverage.value, [key]: true }
    })
    return read
  }

  /** The list of a network's dataset, read once */
  function ensureList(key: string, dataset: string): Promise<Station[]> {
    const network = catalog.value[key]
    if (!network)
      return Promise.resolve([])
    const id = `${key}|${dataset}`
    let asked = listsAsked.get(id)
    if (!asked) {
      asked = catalogRequests(() => withinDeadline(signal => $fetch<StationsResponse>('/api/stations', { query: { provider: network.provider, network: network.network, parameters: dataset, all: true }, ...API_FETCH, signal })))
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

  /**
   * Reads what the suggestions lacked (`Suggestions['needs']`), each need on its own: one that fails does not stop the others, and is not asked
   * again by the next keystroke, which would fetch a whole station list for every character, but after `SUGGESTION_RETRY_MS` (or at once where
   * `explicit`: Ctrl+Space is the reader asking). Answers whether something came, so that the suggestions are asked for again.
   */
  async function ensureForSuggestions(needs: Suggestions['needs'], explicit = false): Promise<boolean> {
    // a failure is kept for each list (and coverage) that failed, so that a need that names the same list among other datasets is left alone too;
    // a list that has arrived since is no failure, whatever was kept of it
    const held = (id: string) => id.startsWith('stations|') && listsHeld.has(id.slice('stations|'.length))
    const worthAsking = (id: string) => held(id) || Date.now() - (needsFailed.get(id) ?? -Infinity) >= SUGGESTION_RETRY_MS
    const reads = [
      ...needs.coverage.map(key => ({ ids: [`coverage|${key}`], read: () => ensureCoverage(key) })),
      // the lists of the datasets the suggestions named (the query's own, or the network's default for the `stations` table)
      ...needs.stations.map(need => ({ ids: need.datasets.map(dataset => `stations|${need.network}|${dataset}`), read: () => ensureStations(need.network, need.datasets) })),
    ].filter(({ ids }) => explicit || ids.every(worthAsking))
    const settled = await Promise.allSettled(reads.map(({ read }) => read()))
    settled.forEach((outcome, index) => {
      for (const id of reads[index]!.ids) {
        // a list of the need that did arrive is no failure
        if (outcome.status === 'fulfilled' || held(id))
          needsFailed.delete(id)
        else
          needsFailed.set(id, Date.now())
      }
    })
    return settled.some(outcome => outcome.status === 'fulfilled')
  }

  /** The stations of the lists of these datasets of a network, all of which must be in hand (for the suggestions); the lists of other datasets are no part of it */
  function stationsOf(key: string, datasets: readonly string[]): readonly ListedStation[] | undefined {
    void listsVersion.value
    const held = datasets.map(dataset => listsHeld.get(`${key}|${dataset}`))
    if (!datasets.length || held.some(list => !list))
      return undefined
    return held.length === 1 ? held[0] : mergeStations(held as Station[][])
  }

  return { catalog, providersStatus: status, providersState, reloadProviders, failedCoverage, ensureProviders, ensureCoverage, ensureStations, ensureForSuggestions, stationsOf, keyOf: networkKey }
}

/** Forgets what was read, for the tests: the lists and the coverages are kept for the visit, which a test is not */
export function forgetQueryCaches() {
  coverageAsked.clear()
  listsAsked.clear()
  listsHeld.clear()
  needsFailed.clear()
  listsVersion.value = 0
  glossaryAsked = null
}
