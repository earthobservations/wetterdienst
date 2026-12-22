import type { ChipApi, ChipContext, ChipEnv } from '../../app/utils/ask/chip'
import { describe, expect, it, vi } from 'vitest'
import { download } from '../../app/utils/ask/chips/download'

// The download question (GH-4964): the networks whose coverage could not be read are counted and said, so that a list short of one is not read as the whole of it.
// A network that has no hourly resolution answers a 404, which is no gap in the list.

const provider = (name: string, networks: string[]) => ({ provider: name, name_short: name.toUpperCase(), country_code: 'DE', networks: networks.map(network => ({ network, kind: 'observation' })) })
const COVERED = { hourly: { datasets: { temperature_air: { parameters: [{ name: 'temperature_air_mean_2m' }] } } } }

function failure(status?: number) {
  const error = Object.assign(new Error('failed'), { name: 'FetchError' }) as Error & { response?: { status: number }, statusCode?: number }
  if (status) {
    error.response = { status }
    error.statusCode = status
  }
  return error
}

/** Answers for each `provider/network`: its coverage, or its failure */
function api(answers: Record<string, unknown>) {
  const coverage = vi.fn(async (query: Record<string, string>) => {
    const answer = answers[`${query.provider}/${query.network}`]
    if (answer instanceof Error)
      throw answer
    return answer
  })
  return {
    providers: async () => [provider('dwd', ['observation']), provider('noaa', ['ghcn']), provider('fmi', ['observation']), provider('chmi', ['observation'])],
    coverage,
    kept: <T>(_key: string, load: () => Promise<T>) => load(),
  } as unknown as ChipApi
}
const context = { formatLanguage: 'en' } as ChipContext
/** What the chip loads, typed: the chip's own types are generic over what each chip loads */
const loadOf = (chipApi: ChipApi) => download.load(context, chipApi) as Promise<{ sources: Array<{ provider: string }>, unchecked: number }>
const env = {
  t: (key: string) => key,
  place: { id: '02564', name: 'Kiel-Holtenau', latitude: 54.3, longitude: 10.1 },
  number: (value: number) => String(value),
} as unknown as ChipEnv

describe('the networks the download question could not check', () => {
  it('counts the ones that no answer came to, a 429 or a 5xx, and leaves the 404 of a network with no hourly data out of the count', async () => {
    const loaded = await loadOf(api({
      'dwd/observation': COVERED,
      'noaa/ghcn': failure(404),
      'fmi/observation': failure(503),
      'chmi/observation': failure(),
    }))
    expect(loaded.sources.map(source => source.provider)).toEqual(['dwd'])
    expect(loaded.unchecked).toBe(2)
  })

  it('counts a 429 and a 500 as well, and no network where every answer came', async () => {
    expect((await loadOf(api({ 'dwd/observation': COVERED, 'noaa/ghcn': failure(429), 'fmi/observation': failure(500), 'chmi/observation': COVERED }))).unchecked).toBe(2)
    expect((await loadOf(api({ 'dwd/observation': COVERED, 'noaa/ghcn': failure(404), 'fmi/observation': failure(404), 'chmi/observation': COVERED }))).unchecked).toBe(0)
  })

  it('says it under the list, and says nothing where every network was checked', () => {
    const sources = [{ provider: 'dwd', name: 'DWD', countryCode: 'DE', network: 'observation', dataset: 'temperature_air', parameter: 'temperature_air_mean_2m' }]
    expect(download.present({ sources, unchecked: 1 } as never, {} as never, env, {}).note).toBe('ask.download.incomplete')
    expect(download.present({ sources, unchecked: 0 } as never, {} as never, env, {}).note).toBe('')
  })

  it('does not call the list empty without saying that a network was not checked', () => {
    expect(download.empty({ sources: [], unchecked: 0 }, env, {})).toBe('ask.download.none')
    expect(download.empty({ sources: [], unchecked: 2 }, env, {})).toBe('ask.download.incomplete')
  })
})
