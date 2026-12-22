import type { TemperatureSource } from '../../answers'
import type { AnswerAction, ChipApi, ChipPlace, NumberLine } from '../chip'
import { COVERAGE_REQUESTS_AT_ONCE, HOURLY_TEMPERATURE, hourlyNetworks, hourlyTemperatureIn, mapLimited } from '../../answers'
import { flagEmoji } from '../../country'
import { PLACE_REACH_KM } from '../../place-stations'
import { isOutage } from '../../request-error'
import { defineChip, stationOf } from '../chip'

// Where can I download hourly temperatures? The backend's providers and their coverage (GH-3518). The answer does not depend
// on the place or the language, so what is found is kept for the visit.

/**
 * The state key the services found are kept under: the services that publish hourly air temperature are looked up once
 * for the visit and not again for each place the reader tries. The coverage of each measurement network is asked for a
 * few at a time: the list of providers does not say which have an hourly resolution, and those that have none answer a
 * 404, which is no answer to keep.
 */
export const SOURCES_STATE = 'download-sources'

/** What the question found: the services, and how many networks could not be checked (GH-4964), which the answer says, as the list may be incomplete */
export interface FoundSources {
  sources: TemperatureSource[]
  unchecked: number
}

async function findSources(api: ChipApi): Promise<FoundSources> {
  let unchecked = 0
  const found = await mapLimited(hourlyNetworks(await api.providers()), COVERAGE_REQUESTS_AT_ONCE, async ({ provider, network }) => {
    try {
      const coverage = await api.coverage({ provider: provider.provider, network, resolutions: 'hourly' })
      const hit = hourlyTemperatureIn(coverage)
      return hit ? { provider: provider.provider, name: provider.name_short, countryCode: provider.country_code, network, ...hit } : null
    }
    catch (error) {
      // a network whose coverage could not be read is left out of the list, not guessed at, and counted: no answer, a 429 or a 5xx is no "has no hourly data"
      // (which the 404 of a resolution it lacks is, and is no count)
      if (isOutage(error))
        unchecked++
      return null
    }
  })
  return { sources: found.filter((source): source is TemperatureSource => source !== null), unchecked }
}

/** Whether the place's own station is the DWD measuring stations' and is one to name: a station within reach, or a place that is a station (GH-3791: a town beyond 50 km has none, and no station is offered for it) */
const hasStation = (place: ChipPlace) => !place.town || place.town.station.distanceKm <= PLACE_REACH_KM

function sourceLink(source: TemperatureSource, place: ChipPlace) {
  return {
    path: '/explorer',
    query: {
      mode: 'station',
      provider: source.provider,
      network: source.network,
      resolution: 'hourly',
      dataset: source.dataset,
      parameters: source.parameter,
      // the place's station, where the service is the place's own and the place has one near it
      ...(source.provider === 'dwd' && source.network === 'observation' && hasStation(place) ? { stations: stationOf(place).id } : {}),
    },
  }
}

export const download = defineChip({
  id: 'download',
  icon: 'i-ph-download-simple',
  tool: 'explorer',
  question: env => env.t('ask.q.download'),
  from: 'ask.from.download',
  // the answer is a count of services, a sentence of its own: there is no scale
  scale: {},
  verdictStyle: 'sentence',
  credit: null,
  i18n: [
    'ask.q.download',
    'ask.from.download',
    'ask.download.answer',
    'ask.download.detail',
    'ask.download.none',
    'ask.download.incomplete',
    'ask.download.api',
    'ask.download.station',
  ],

  async load({ formatLanguage }, api): Promise<FoundSources> {
    const found = await api.kept(SOURCES_STATE, () => findSources(api), found => found.unchecked === 0)
    const collator = new Intl.Collator(formatLanguage)
    return {
      // the place's own service first, the rest by name
      sources: found.sources.toSorted((a, b) => Number(b.provider === 'dwd') - Number(a.provider === 'dwd') || collator.compare(a.name, b.name)),
      unchecked: found.unchecked,
    }
  },

  answer: found => found.sources.length ? found : null,

  present: ({ sources, unchecked }, _loaded, { t, place, number }) => ({
    verdict: t('ask.download.answer', { count: sources.length }),
    details: [t('ask.download.detail')],
    chart: null,
    list: {
      testId: 'answer-sources',
      items: sources.map(source => ({
        key: `${source.provider}/${source.network}`,
        to: sourceLink(source, place),
        mark: flagEmoji(source.countryCode),
        title: source.name,
        detail: `${source.network} · ${source.dataset}`,
        // the station the link opens: named as the station it is, and for a town with its distance from it ("Andechs-Rothenfeld, 37 km from Bad Tölz"), not by the name of the town
        ...(source.provider === 'dwd' && source.network === 'observation' && hasStation(place)
          ? { place: place.town ? t('ask.download.station', { station: stationOf(place).name, distance: number(place.town.station.distanceKm, 0), place: place.name }) : place.name }
          : {}),
      })),
    },
    // the networks that could not be checked: said, so that a list that is short of one is not read as the whole of it
    note: unchecked ? t('ask.download.incomplete') : '',
  }),

  explanation: {
    topics: ['temperature', 'observation-forecast-derived'],
    steps: ['providers', 'coverage', 'order'],
    formulas: [],
    rules: [
      { id: 'networks', kind: 'selection', cites: [], own: true },
      { id: 'hourly-temperature', kind: 'selection', own: true, cites: [{ work: 'wmo-8-i', at: '§2.1.4.2.1' }] },
      { id: 'order', kind: 'selection', cites: [], own: true },
    ],
    limits: ['coverage', 'definitions', 'licences'],
    data: {
      provider: null,
      network: null,
      dataset: null,
      parameters: [],
      // a list of services, not a dataset: the Explorer holds the data of each, the Providers page the list
      open: () => null,
    },
    numbers: ({ sources }): NumberLine[] => [
      { id: 'count', params: { count: sources.length } },
      { id: 'parameters', params: { names: HOURLY_TEMPERATURE.join(', ') } },
    ],
  },

  // no service found, and none that is known not to have one where a network could not be checked: the same sentence, with what is missing
  // where a network could not be checked, "none" would be a guess: the list is said to be short and nothing more
  empty: (loaded, { t }) => loaded?.unchecked ? t('ask.download.incomplete') : t('ask.download.none'),

  actions: ({ t }): AnswerAction[] => [{ key: 'api', label: t('ask.download.api'), to: '/api' }],
})
