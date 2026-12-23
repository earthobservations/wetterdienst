import type { Station } from '#shared/types/api'
import { registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery, setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtData } from '#imports'
import { CATALOG_REQUESTS_AT_ONCE, forgetQueryCaches, SUGGESTION_RETRY_MS, useQueryCatalog } from '~/composables/useQueryCatalog'
import { coverageAnswer, glossaryAnswer } from '../fixtures/coverage'
import { providersAnswer } from '../fixtures/providers'

// What the Query page reads for its suggestions (GH-4554, GH-4703, GH-4704): the station lists and the coverages, each need on its own,
// and a failed one left alone until it is worth asking again

const STATIONS: Station[] = [
  { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 9.99, elevation: 11, start_timestamp: '1891-01-01T00:00:00+00:00', end_timestamp: null },
]
const COVERAGE = coverageAnswer({ daily: { description: null, datasets: { climate_summary: { description: 'Daily.', parameters: [{ name: 'temperature_air_mean_2m', name_original: 'tmk', unit_type: 'temperature', unit: 'degree_celsius', description: 'Mean.' }] } } } })

/** What the endpoints answer: `path|provider` listed here fails, the rest answer */
const failing = new Set<string>()
const asked: { path: string, provider: string | undefined }[] = []
/** A gate the coverage and list endpoints wait at, and how many requests are inside it and were at most: for the test of how many are asked at once (GH-4938) */
let gate: Promise<void> | null = null
let inside = 0
let mostInside = 0
for (const path of ['providers', 'coverage', 'glossary', 'stations']) {
  registerEndpoint(`/api/${path}`, async (event) => {
    const query = getQuery(event) as Record<string, string>
    if (path === 'providers')
      return providersAnswer()
    asked.push({ path, provider: query.provider })
    if (gate && (path === 'coverage' || path === 'stations')) {
      mostInside = Math.max(mostInside, ++inside)
      try {
        await gate
      }
      finally {
        inside--
      }
    }
    if (query.provider && failing.has(`${path}|${query.provider}`)) {
      setResponseStatus(event, 500)
      return { type: 'urn:wetterdienst:problem:upstream', title: 'Internal Server Error', status: 500, detail: 'no' }
    }
    return path === 'coverage' ? COVERAGE : path === 'glossary' ? glossaryAnswer([]) : { stations: STATIONS }
  })
}
const askedOf = (path: string, provider?: string) => asked.filter(entry => entry.path === path && (!provider || entry.provider === provider))

async function catalogWith(...keys: string[]) {
  const catalogue = useQueryCatalog()
  await vi.waitFor(() => expect(keys.every(key => catalogue.catalog.value[key])).toBe(true))
  return catalogue
}

beforeEach(() => {
  // the wait before a failed read is asked again is the clock's, which the test sets
  vi.useFakeTimers({ toFake: ['Date'] })
})

afterEach(() => {
  vi.useRealTimers()
  gate = null
  inside = 0
  mostInside = 0
  failing.clear()
  asked.length = 0
  forgetQueryCaches()
  clearNuxtData()
})

describe('what the suggestions ask for', () => {
  const need = (network: string) => ({ coverage: [], stations: [{ network, datasets: ['daily/climate_summary'] }] })

  it('reads a station list once, and a list that fails is not asked for again by the next keystroke', async () => {
    failing.add('stations|dwd')
    const { ensureForSuggestions } = await catalogWith('dwd.observation')
    expect(await ensureForSuggestions(need('dwd.observation'))).toBe(false)
    expect(askedOf('stations')).toHaveLength(1)
    // a keystroke each: the same need, not asked for within the wait
    for (let keystroke = 0; keystroke < 5; keystroke++)
      expect(await ensureForSuggestions(need('dwd.observation'))).toBe(false)
    expect(askedOf('stations')).toHaveLength(1)
    // after the wait, one more
    vi.setSystemTime(Date.now() + SUGGESTION_RETRY_MS)
    await ensureForSuggestions(need('dwd.observation'))
    expect(askedOf('stations')).toHaveLength(2)
    // and where it is mended, it comes
    failing.clear()
    vi.setSystemTime(Date.now() + SUGGESTION_RETRY_MS)
    expect(await ensureForSuggestions(need('dwd.observation'))).toBe(true)
    expect(askedOf('stations')).toHaveLength(3)
  })

  it('keeps a failure for the list, not for the datasets a need names it with', async () => {
    failing.add('stations|dwd')
    const { ensureForSuggestions } = await catalogWith('dwd.observation')
    await ensureForSuggestions({ coverage: [], stations: [{ network: 'dwd.observation', datasets: ['daily/climate_summary', 'hourly/air_temperature'] }] })
    const first = askedOf('stations').length
    // the query reads one dataset less: its list is the one that failed
    await ensureForSuggestions(need('dwd.observation'))
    expect(askedOf('stations')).toHaveLength(first)
  })

  it('asks for a list that never failed, though another list of its need once did and has been read since', async () => {
    failing.add('stations|dwd')
    const { ensureForSuggestions, ensureStations } = await catalogWith('dwd.observation')
    await ensureForSuggestions(need('dwd.observation'))
    // mended, and read by a run of the query: the list is in hand
    failing.clear()
    await ensureStations('dwd.observation', ['daily/climate_summary'])
    const before = askedOf('stations').length
    // a dataset more is joined within the wait: its list is the one to read
    expect(await ensureForSuggestions({ coverage: [], stations: [{ network: 'dwd.observation', datasets: ['daily/climate_summary', 'hourly/air_temperature'] }] })).toBe(true)
    expect(askedOf('stations')).toHaveLength(before + 1)
  })

  it('asks again at once where the reader asks for the suggestions, and a run of the query always asks', async () => {
    failing.add('stations|dwd')
    const { ensureForSuggestions, ensureStations } = await catalogWith('dwd.observation')
    await ensureForSuggestions(need('dwd.observation'))
    await ensureForSuggestions(need('dwd.observation'), true)
    expect(askedOf('stations')).toHaveLength(2)
    await expect(ensureStations('dwd.observation', ['daily/climate_summary'])).rejects.toThrow()
    expect(askedOf('stations')).toHaveLength(3)
  })

  it('leaves each need to itself: one network\'s coverage that fails stops no other network\'s list', async () => {
    failing.add('coverage|aemet')
    const { ensureForSuggestions, stationsOf } = await catalogWith('dwd.observation', 'aemet.observation')
    const answered = await ensureForSuggestions({ coverage: ['aemet.observation'], stations: [{ network: 'dwd.observation', datasets: ['daily/climate_summary'] }] })
    expect(answered).toBe(true)
    expect(askedOf('coverage', 'aemet')).toHaveLength(1)
    expect(stationsOf('dwd.observation', ['daily/climate_summary'])).toEqual(STATIONS)
    // the failed coverage is left alone for the wait
    await ensureForSuggestions({ coverage: ['aemet.observation'], stations: [] })
    expect(askedOf('coverage', 'aemet')).toHaveLength(1)
  })

  it('answers that nothing came where every need failed or was left alone, so the suggestions are not asked for again', async () => {
    failing.add('stations|dwd')
    failing.add('stations|aemet')
    const { ensureForSuggestions } = await catalogWith('dwd.observation', 'aemet.observation')
    expect(await ensureForSuggestions({ coverage: [], stations: [{ network: 'dwd.observation', datasets: ['daily/climate_summary'] }, { network: 'aemet.observation', datasets: ['daily/climate_summary'] }] })).toBe(false)
    expect(await ensureForSuggestions({ coverage: [], stations: [{ network: 'dwd.observation', datasets: ['daily/climate_summary'] }] })).toBe(false)
    expect(askedOf('stations')).toHaveLength(2)
  })
})

describe('how many reads of the catalogue are under way at once (GH-4938)', () => {
  const datasets = Array.from({ length: 10 }, (_, index) => `daily/dataset_${index}`)

  async function released(hold: () => void, wanted: number) {
    // everything that may go out has, and it is no more than the limit: a read past it would show as a request inside the gate
    await vi.waitFor(() => expect(inside).toBe(wanted))
    // and that no more come: the ones a broken limit would send go out in the same turn
    await new Promise(resolve => setTimeout(resolve, 20))
    const most = mostInside
    hold()
    return most
  }

  it('asks for the lists of the datasets of a network a few at a time, and gets them all', async () => {
    let open!: () => void
    gate = new Promise<void>((resolve) => {
      open = resolve
    })
    const { ensureStations } = await catalogWith('dwd.observation')
    const reading = ensureStations('dwd.observation', datasets)
    const most = await released(open, CATALOG_REQUESTS_AT_ONCE)
    expect(most).toBe(CATALOG_REQUESTS_AT_ONCE)
    // the rest wait for a place: 4 are asked for now, and the others when these answer
    expect(asked.filter(entry => entry.path === 'stations').length).toBeLessThanOrEqual(CATALOG_REQUESTS_AT_ONCE)
    await reading
    expect(askedOf('stations')).toHaveLength(10)
    expect(mostInside).toBe(CATALOG_REQUESTS_AT_ONCE)
  })

  it('counts the coverages and the lists of the suggestions together, whatever asks for them', async () => {
    let open!: () => void
    gate = new Promise<void>((resolve) => {
      open = resolve
    })
    const { ensureForSuggestions } = await catalogWith('dwd.observation', 'aemet.observation')
    const reading = ensureForSuggestions({
      coverage: ['dwd.observation', 'aemet.observation'],
      stations: [{ network: 'dwd.observation', datasets: datasets.slice(0, 5) }, { network: 'aemet.observation', datasets: datasets.slice(5) }],
    })
    const most = await released(open, CATALOG_REQUESTS_AT_ONCE)
    expect(most).toBe(CATALOG_REQUESTS_AT_ONCE)
    expect(await reading).toBe(true)
    expect(askedOf('coverage')).toHaveLength(2)
    expect(askedOf('stations')).toHaveLength(10)
    expect(mostInside).toBe(CATALOG_REQUESTS_AT_ONCE)
  })
})

// the page is left and come back to: what was read once is kept for the visit, and each catalogue made of it is filled (GH-5006)
describe('a network read through an earlier instance of the composable', () => {
  it('has its datasets in the catalogue of the next one, with one read for both', async () => {
    const first = await catalogWith('dwd.observation')
    await first.ensureCoverage('dwd.observation')
    const second = await catalogWith('dwd.observation')
    await second.ensureCoverage('dwd.observation')
    expect(second.catalog.value['dwd.observation']!.datasets).toEqual(first.catalog.value['dwd.observation']!.datasets)
    expect(second.catalog.value['dwd.observation']!.datasets).not.toBeNull()
    expect(askedOf('coverage', 'dwd')).toHaveLength(1)
  })

  it('is told as failed to the one that asked while the read was still under way, and is read again at its next ask', async () => {
    let open!: () => void
    gate = new Promise<void>((resolve) => {
      open = resolve
    })
    failing.add('coverage|dwd')
    const first = await catalogWith('dwd.observation')
    const second = await catalogWith('dwd.observation')
    const reads = Promise.allSettled([first.ensureCoverage('dwd.observation'), second.ensureCoverage('dwd.observation')])
    open()
    expect((await reads).map(read => read.status)).toEqual(['rejected', 'rejected'])
    expect(second.failedCoverage.value['dwd.observation']).toBe(true)
    failing.clear()
    await second.ensureCoverage('dwd.observation')
    expect(second.failedCoverage.value['dwd.observation']).toBeUndefined()
    expect(second.catalog.value['dwd.observation']!.datasets).not.toBeNull()
  })
})

describe('the stations in hand', () => {
  it('follow a list read through another instance of the composable', async () => {
    const reading = await catalogWith('dwd.observation')
    const watching = useQueryCatalog()
    const seen = computed(() => watching.stationsOf('dwd.observation', ['daily/climate_summary']))
    const changes = vi.fn()
    watch(seen, changes)
    expect(seen.value).toBeUndefined()
    await reading.ensureStations('dwd.observation', ['daily/climate_summary'])
    await nextTick()
    expect(seen.value).toEqual(STATIONS)
    expect(changes).toHaveBeenCalledTimes(1)
  })
})
