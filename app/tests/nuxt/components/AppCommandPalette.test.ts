import type { DOMWrapper } from '@vue/test-utils'
import { mockNuxtImport, mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { setResponseStatus } from 'h3'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtData, clearNuxtState } from '#app'
import AppCommandPalette from '~/components/AppCommandPalette.vue'
import { DEFAULT_PLACE } from '~/composables/usePlace'
import { useSavedPlaces } from '~/composables/useSavedPlaces'
import { SEARCH_STATIONS_DEFAULTS, useSettings } from '~/composables/useSettings'
import { forgetDocsIndex } from '~/utils/docs-search'
import { buildIndex } from '~/utils/search-index'
import { glossaryAnswer } from '../fixtures/coverage'
import { providersAnswer } from '../fixtures/providers'

// The command palette of the search (GH-3518): the ARIA combobox with a listbox, its keys, and what it finds.

// where a choice of the palette goes: the router is not asked to load the page
const { navigateTo } = vi.hoisted(() => ({ navigateTo: vi.fn() }))
mockNuxtImport('navigateTo', () => navigateTo)

registerEndpoint('/api/providers', () => providersAnswer())
// the glossary, as the backend answers it, cut down to what the search reads; counted, since it is asked for when the search opens and not before
let glossaryRequests = 0
registerEndpoint('/api/glossary', () => {
  glossaryRequests++
  return glossaryAnswer([
    { name: 'temperature_dew_point_mean_2m', unit_type: 'temperature', unit: 'degree_celsius', unit_symbol: '°C', description: 'The temperature at which the air is saturated with water vapour' },
    { name: 'temperature_air_mean_2m', unit_type: 'temperature', unit: 'degree_celsius', unit_symbol: '°C', description: 'Mean temperature of the air two metres above the ground' },
    { name: 'temperature_air_max_2m', unit_type: 'temperature', unit: 'degree_celsius', unit_symbol: '°C', description: 'Highest temperature of the air two metres above the ground' },
    { name: 'temperature_air_min_2m', unit_type: 'temperature', unit: 'degree_celsius', unit_symbol: '°C', description: 'Lowest temperature of the air two metres above the ground' },
    { name: 'temperature_soil_mean_0_05m', unit_type: 'temperature', unit: 'degree_celsius', unit_symbol: '°C', description: 'Mean temperature of the soil at five centimetres' },
    { name: 'temperature_wet_mean_2m', unit_type: 'temperature', unit: 'degree_celsius', unit_symbol: '°C', description: 'Wet-bulb temperature two metres above the ground' },
    { name: 'wind_speed', unit_type: 'speed', unit: 'meter_per_second', unit_symbol: 'm/s', description: 'Mean speed of the wind' },
  ])
})
// the index of the documentation's sections, which the docs build writes (GH-3419), counted like the glossary; a file that is not an index is what the app's shell answers a missing one with
let docsIndexRequests = 0
let docsIndexMissing = false
/** The answer of the index held back (`docsIndexHeld`) until a test lets it go: the index that arrives after the first results */
let docsIndexHeld = false
let releaseDocsIndex: (() => void) | null = null
const DOCS_INDEX = buildIndex([
  { kind: 'docs-page', title: 'Docker', alias: 'docker', summary: 'The image and what it holds', to: '/docs/usage/docker' },
  { kind: 'docs', title: 'Docker Compose', context: 'Docker', contextAsText: true, summary: 'Run the backend and the app together', to: '/docs/usage/docker#docker-compose' },
  { kind: 'docs', title: 'Docker', context: 'Scheduling', contextAsText: true, summary: 'Run a job in a container', to: '/docs/usage/scheduling#docker' },
  // pages whose text says the code of an airport and the word `dark`: neither makes the text a word, or a documentation page the first of what the search finds
  { kind: 'docs-page', title: 'Find a station by id', alias: 'station ids', text: 'Hamburg airport is EDDH, Frankfurt EDDF', to: '/docs/usage/station_ids' },
  // a page whose text has station ids, as the documentation of the ids has them, and one whose title is one (GH-5374)
  { kind: 'docs-page', title: 'Station ids', alias: 'ids', text: 'WMO 10381, WIGOS 0-20000-0-10381, ICAO EDDB, at Dresden 01048', to: '/docs/usage/ids' },
  { kind: 'docs-page', title: 'Wetterdienst', alias: 'docs', summary: 'Everything about it', text: 'The docs', to: '/docs' },
  { kind: 'docs-page', title: 'The station 10999', summary: 'A page about one station', to: '/docs/usage/station-10999' },
  { kind: 'docs', title: 'Dark mode', context: 'Web app', contextAsText: true, summary: 'The theme follows the system', to: '/docs/web-app/search-and-settings' },
  { kind: 'docs-page', title: 'Dew point', alias: 'dew point', summary: 'The temperature at which the air is saturated', to: '/docs/data/dew-point' },
  { kind: 'docs-page', title: 'Compact format', alias: 'compact', summary: 'A text of a header and tables', to: '/docs/usage/compact' },
  { kind: 'docs-page', title: 'Interpolation & Summary', alias: 'interpolation', summary: 'A series for a place between stations', to: '/docs/usage/interpolation' },
])
registerEndpoint('/docs-search.json', async () => {
  docsIndexRequests++
  if (docsIndexHeld) {
    await new Promise<void>((resolve) => {
      releaseDocsIndex = resolve
    })
  }
  return docsIndexMissing ? '<!doctype html><title>Wetterdienst</title>' : DOCS_INDEX
})
const stationQueries: string[] = []
const stationNetworks: string[] = []
let failStations = false
let noForecastStations = false
/** The stations of the place mode that never answer (`hangStations`) until the test lets them go: a backend that hangs, which the request's own deadline ends */
let hangStations = false
let releaseStations: (() => void) | null = null
registerEndpoint('/api/stations', async (event) => {
  if (failStations) {
    setResponseStatus(event, 500)
    return { detail: 'down' }
  }
  const query = new URL(event.path, 'http://localhost').searchParams
  const name = query.get('name') ?? ''
  stationQueries.push(name)
  stationNetworks.push(`${query.get('provider')}/${query.get('network')}`)
  if (hangStations) {
    await new Promise<void>((resolve) => {
      releaseStations = resolve
    })
  }
  // the measuring stations, as the places of the questions are looked for: one that reports and one that stopped
  if (query.get('network') === 'observation') {
    return {
      stations: [
        { station_id: '00183', name: 'Arkona', region: 'Mecklenburg-Vorpommern', latitude: 54.68, longitude: 13.43, elevation: 42, start_timestamp: '1991-01-01T00:00:00+00:00', end_timestamp: null },
        { station_id: '00198', name: 'Artern', region: 'Thüringen', latitude: 51.37, longitude: 11.29, elevation: 164, start_timestamp: '1991-01-01T00:00:00+00:00', end_timestamp: '2018-12-31T00:00:00+00:00' },
      ],
    }
  }
  if (noForecastStations)
    return { stations: [] }
  return { stations: [{ station_id: '10384', name: 'BERLIN-TEMPELHOF', region: null, latitude: 52.47, longitude: 13.4, elevation: 49, start_timestamp: null, end_timestamp: null }] }
})

// the stations of the three networks the search matches by name, as the app's server answers them (GH-3790): what is asked is counted
const searchQueries: Array<{ q: string, limit: string, lists: string }> = []
let searchMode: 'answer' | 'fail' | 'pending-once' | 'pending-always' | 'slow' | 'none' = 'answer'
/** The answer of the server that a test holds back (`slow`) until it lets it go */
let releaseSearch: (() => void) | null = null
let pendingServed = 0
const match = (station_id: string, name: string, extra: Record<string, unknown> = {}) => ({ station_id, name, latitude: 52.4, longitude: 13.4, wmo_id: null, first_year: 1950, last_year: null, reporting: true, ...extra })
registerEndpoint('/_search/stations', async (event) => {
  const query = new URL(event.path, 'http://localhost').searchParams
  searchQueries.push({ q: query.get('q') ?? '', limit: query.get('limit') ?? '', lists: query.get('lists') ?? '' })
  if (searchMode === 'fail') {
    setResponseStatus(event, 500)
    return { detail: 'down' }
  }
  if (searchMode === 'slow') {
    await new Promise<void>((resolve) => {
      releaseSearch = resolve
    })
  }
  // no station of any list answers the text, and none is being read
  if (searchMode === 'none')
    return { query: query.get('q'), networks: [], pending: [], failed: [] }
  const lists = (query.get('lists') ?? '').split(',')
  const networks = [
    { network: 'measured', total: 2, stations: [match('00403', 'Berlin-Dahlem (FU)'), match('00430', 'Berlin-Marzahn', { reporting: false, last_year: 2019 })] },
    { network: 'ghcn', total: 14, stations: ['BERLIN', 'BERLIN TEGEL', 'BERLIN-SCHONEFELD', 'BERLIN-BRANDENBURG'].map((name, index) => match(`GM00000${index}`, name)) },
  ].filter(found => lists.includes(found.network))
  // a list that is never there: no station of the two others, and the third still being read
  if (searchMode === 'pending-always')
    return { query: query.get('q'), networks: [], pending: ['ghcn'], failed: [] }
  // a list that is still being read the first time it is asked, and there the next
  if (searchMode === 'pending-once' && pendingServed++ === 0)
    return { query: query.get('q'), networks: networks.filter(found => found.network !== 'ghcn'), pending: ['ghcn'], failed: [] }
  return { query: query.get('q'), networks, pending: [], failed: [] }
})
// the search of every network for an id (GH-4286): it takes seconds, so the test decides when it is done
const idQueries: Array<Record<string, string>> = []
let releaseIds: (() => void) | null = null
let idAnswer: 'rows' | 'none' | 'fail' = 'rows'
registerEndpoint('/api/station-ids', async (event) => {
  idQueries.push(Object.fromEntries(new URL(event.path, 'http://localhost').searchParams))
  await new Promise<void>((resolve) => {
    releaseIds = resolve
  })
  if (idAnswer === 'fail') {
    setResponseStatus(event, 502)
    return { detail: 'down' }
  }
  const row = (extra: Record<string, unknown>) => ({ resolution: 'daily', dataset: 'climate_summary', name: 'X', latitude: 53.6, longitude: 10, elevation: 11, wmo_id: '10381', wigos_id: null, icao_id: null, matched_by: 'wmo_id', match: 'direct', ...extra })
  return {
    stations: idAnswer === 'none'
      ? []
      : [
          row({ provider: 'noaa', network: 'ghcn', resolution: 'daily', dataset: 'data', station_id: 'GM000010381', name: 'BERLIN-DAHLEM', match: 'equivalent' }),
          row({ provider: 'dwd', network: 'observation', station_id: '00403', name: 'Berlin-Dahlem (FU)' }),
          row({ provider: 'metno', network: 'observation', resolution: 'hourly', dataset: 'temperature_air', station_id: 'SN18700', name: 'OSLO-BLINDERN' }),
        ],
  }
})

// the places by name, as the app's server answers them from Photon (GH-3790, GH-3791): what is asked is counted; only "bad tölz" and "paris" have places
const placeQueries: Array<{ q: string, lang: string }> = []
let placesMode: 'answer' | 'off' | 'fail' | 'slow-first' | 'held' = 'answer'
/** The first answer of the server that a test holds back (`slow-first`) until it lets it go */
let releasePlaces: (() => void) | null = null
/** The answer of the places that a test holds back (`held`, for every text) until it lets them go */
let placesGate: Promise<void> = Promise.resolve()
const osmPlace = (id: string, name: string, kind: string, region: string | null, latitude: number, longitude: number) => ({ id, name, kind, region, latitude, longitude })
const PLACES: Record<string, ReturnType<typeof osmPlace>[]> = {
  'bad t': [osmPlace('N240109189', 'Bad Tölz', 'town', 'Bayern, Deutschland', 47.7614, 11.5583), osmPlace('R2145290', 'Landkreis Bad Tölz-Wolfratshausen', 'county', 'Bayern, Deutschland', 47.78, 11.5)],
  // what the live Photon answers to a word of the documentation (the app's server leaves the streets and the shops out): a district and a river, a mountain
  'docker': [osmPlace('N2', 'Docker River', 'water', 'Australia', -24, 129), osmPlace('R1', 'Docker', 'district', 'Hessen, Deutschland', 50, 9)],
  // the server's order: the city the text is another name of, then the village of the name
  'cologne': [Object.assign(osmPlace('R62578', 'Köln', 'city', 'Nordrhein-Westfalen, Deutschland', 50.94, 6.96), { lead: true }), osmPlace('N4', 'Cologne', 'village', 'Gers, France', 43.72, 0.98)],
  'compact': [osmPlace('N3', 'Compact', 'mountain', 'Deutschland', 50, 9)],
  'paris': [osmPlace('N17807753', 'Paris', 'city', 'Île-de-France, France', 48.8566, 2.3522), osmPlace('N118', 'Paris', 'city', 'Texas, United States', 33.6609, -95.5555)],
}
registerEndpoint('/_search/places', async (event) => {
  const query = new URL(event.path, 'http://localhost').searchParams
  const q = query.get('q') ?? ''
  placeQueries.push({ q, lang: query.get('lang') ?? '' })
  if (placesMode === 'off')
    return { query: q, state: 'off', places: [], attribution: '© OpenStreetMap contributors' }
  if (placesMode === 'fail') {
    setResponseStatus(event, 503)
    return { type: 'urn:wetterdienst:problem:places-busy', title: 'Service Unavailable', status: 503, detail: 'busy' }
  }
  // the first request is held back until the test lets it go: a newer text overtakes it
  if (placesMode === 'slow-first' && placeQueries.length === 1) {
    await new Promise<void>((resolve) => {
      releasePlaces = resolve
    })
  }
  if (placesMode === 'held')
    await placesGate
  const key = Object.keys(PLACES).find(name => q.toLowerCase().startsWith(name))
  return { query: q, state: 'ok', places: key ? PLACES[key] : [], attribution: '© OpenStreetMap contributors' }
})

/** What the reader chose in the settings for the lists of stations of the search: the forecast's points and GHCN daily are on, DWD's measuring stations off */
function chooseLists(chosen: Partial<typeof SEARCH_STATIONS_DEFAULTS>) {
  useSettings().settings.value.searchStations = { ...SEARCH_STATIONS_DEFAULTS, ...chosen }
}

const mounted: Array<{ unmount: () => void }> = []
async function mountPalette() {
  const wrapper = await mountSuspended(AppCommandPalette, { attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}

afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  clearNuxtData()
  stationQueries.length = 0
  stationNetworks.length = 0
  useSettings().settings.value.searchStations = { ...SEARCH_STATIONS_DEFAULTS }
  searchQueries.length = 0
  idQueries.length = 0
  releaseSearch?.()
  releaseSearch = null
  searchMode = 'answer'
  pendingServed = 0
  idAnswer = 'rows'
  releaseIds?.()
  releaseIds = null
  placeQueries.length = 0
  placesMode = 'answer'
  releasePlaces?.()
  releasePlaces = null
  placesGate = Promise.resolve()
  hangStations = false
  releaseStations?.()
  releaseStations = null
  clearNuxtState('places-search-off')
  failStations = false
  docsIndexMissing = false
  docsIndexHeld = false
  noForecastStations = false
  releaseDocsIndex?.()
  releaseDocsIndex = null
  forgetDocsIndex()
  navigateTo.mockClear()
})

describe('the command palette', () => {
  it('has a button that closes it, for a touch screen reader that cannot reach the overlay', async () => {
    const wrapper = await mountPalette()
    const close = wrapper.find('[data-testid="palette-close"]')
    expect(close.attributes('aria-label')).toBe('Close')
    await close.trigger('click')
    expect(wrapper.emitted('done')).toHaveLength(1)
  })

  it('is a combobox that controls a named listbox of grouped, named options', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    const list = wrapper.find('[role="listbox"]')
    expect(input.attributes('aria-label')).toBe('Search')
    expect(input.attributes('aria-expanded')).toBe('true')
    expect(input.attributes('aria-autocomplete')).toBe('list')
    expect(input.attributes('aria-controls')).toBe(list.attributes('id'))
    expect(list.attributes('aria-label')).toBe('Results')
    const groups = list.findAll('[role="group"]')
    expect(groups.length).toBeGreaterThan(3)
    for (const group of groups)
      expect(wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text()).not.toBe('')
    // the first option is the active one, and the field says so
    const options = list.findAll('[role="option"]')
    expect(options[0]!.attributes('aria-selected')).toBe('true')
    expect(input.attributes('aria-activedescendant')).toBe(options[0]!.attributes('id'))
    expect(options.filter(option => option.attributes('aria-selected') === 'true')).toHaveLength(1)
  })

  it('lists every page with the line that says what it is for', async () => {
    const wrapper = await mountPalette()
    const text = wrapper.find('[role="listbox"]').text()
    for (const label of ['Forecast', 'Explorer', 'Climate stripes', 'History', 'Providers', 'Glossary', 'API', 'Home', 'About', 'Support', 'Settings', 'Legal notice', 'Privacy'])
      expect(text, label).toContain(label)
    expect(text).toContain('See a multi-day forecast for your location.')
    expect(text).toContain('Who runs this site, and how to reach them')
  })

  it('lists the map among the tools, with the line that says what it is for, and opens it', async () => {
    const wrapper = await mountPalette()
    const tools = wrapper.findAll('[role="group"]').find(group => group.text().includes('Climate stripes'))!
    const map = tools.findAll('[role="option"]').find(option => option.text().startsWith('Map'))!
    expect(map.text()).toContain('Pick a station or any point on the map for its forecast, climate stripes and measurements.')
    await map.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/map')
  })

  it('finds the stations of three lists by name, each in a group of its own with the provider and network on every result, and opens the map on one', async () => {
    // real timers: Vue ignores a click whose time stamp is earlier than the moment its handler was attached, which a
    // clock that was faked and then restored makes of every click after it
    chooseLists({ measured: true })
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('berl')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
    const groups = wrapper.findAll('[role="group"]')
    const heading = (group: DOMWrapper<Element>) => wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text()
    const headings = groups.map(heading)
    expect(headings.slice(0, 3)).toEqual(['Stations: DWD forecast', 'Stations: DWD measurements', 'Stations: NOAA GHCN daily'])
    const forecast = groups[0]!.find('[role="option"]')
    expect(forecast.text()).toContain('BERLIN-TEMPELHOF')
    expect(forecast.text()).toContain('DWD · MOSMIX forecast · 10384')
    const measured = groups[1]!.findAll('[role="option"]')
    expect(measured).toHaveLength(2)
    expect(measured[0]!.text()).toContain('DWD · measurements · 00403')
    // a station that has stopped says when
    expect(measured[1]!.text()).toContain('DWD · measurements · 00430 · ended 2019')
    expect(groups[2]!.find('[role="option"]').text()).toContain('NOAA · GHCN daily · GM000000')
    // the forecast's points are the backend's own name search, as ever, the other two the app's server
    expect(stationQueries).toEqual(['berl'])
    expect(stationNetworks).toEqual(['dwd/mosmix'])
    expect(searchQueries).toEqual([{ q: 'berl', limit: '4', lists: 'measured,ghcn' }])
    await forecast.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/map?station=10384')
  })

  it('leads a station of DWD\'s measurements and of GHCN daily to the map on their layers', async () => {
    chooseLists({ measured: true })
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Berlin-Dahlem'))
    const options = wrapper.findAll('[role="option"]')
    await options.find(option => option.text().includes('Berlin-Dahlem'))!.trigger('click')
    expect(navigateTo).toHaveBeenLastCalledWith('/map?layer=measured&station=00403')
    await options.find(option => option.text().includes('BERLIN-SCHONEFELD'))!.trigger('click')
    expect(navigateTo).toHaveBeenLastCalledWith('/map?layer=ghcn&station=GM000002')
  })

  it('shows three stations of a network and a last option for the others, which opens the map\'s own search on the text', async () => {
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-SCHONEFELD'))
    const ghcn = wrapper.findAll('[role="group"]').find(group => group.text().includes('GM000000'))!
    const options = ghcn.findAll('[role="option"]')
    // 14 stations: three of them and "11 more", not the four the server sent
    expect(options).toHaveLength(4)
    expect(ghcn.text()).not.toContain('BERLIN-BRANDENBURG')
    expect(options.at(-1)!.text()).toBe('11 more on the map (NOAA GHCN daily)')
    await options.at(-1)!.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/map?layer=ghcn&q=berl')
  })

  it('says the number of stations of each network in the live region, and does not count the option that leads on', async () => {
    chooseLists({ measured: true })
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
    const status = wrapper.find('[role="status"]').text()
    expect(status).toContain('Stations: DWD forecast: 1')
    expect(status).toContain('Stations: DWD measurements: 2')
    expect(status).toContain('Stations: NOAA GHCN daily: 3')
  })

  it('asks a network whose list is still being read again after a pause, says so, and then lists its stations', async () => {
    searchMode = 'pending-once'
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('Still reading a list of stations'))
    expect(wrapper.text()).not.toContain('BERLIN-SCHONEFELD')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-SCHONEFELD'), { timeout: 6000 })
    expect(wrapper.find('[role="status"]').text()).not.toContain('Still reading')
    expect(searchQueries).toHaveLength(2)
  })

  it('shows the forecast\'s points as soon as the backend has them, and not behind the server that is still answering for its lists', async () => {
    searchMode = 'slow'
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
    // the server has been asked and has not answered: GHCN daily is not there, and the live region says that more may follow
    expect(searchQueries).toHaveLength(1)
    expect(wrapper.text()).not.toContain('BERLIN-SCHONEFELD')
    expect(wrapper.find('[role="status"]').text()).toContain('Still reading a list of stations')
    releaseSearch!()
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-SCHONEFELD'))
    expect(wrapper.text()).toContain('BERLIN-TEMPELHOF')
    expect(wrapper.find('[role="status"]').text()).not.toContain('Still reading')
    // one request to each, not a second one for the answer that was shown first
    expect(searchQueries).toHaveLength(1)
    expect(stationQueries).toEqual(['berl'])
  })

  it('ends in the failed state, not in "still reading", when a list is not there after the last attempt', async () => {
    searchMode = 'pending-always'
    vi.useFakeTimers()
    try {
      const wrapper = await mountPalette()
      await wrapper.find('input[role="combobox"]').setValue('berl')
      await vi.advanceTimersByTimeAsync(400)
      // the first answer says it is still being read, and the palette asks again every 3 s, 25 times
      for (let step = 0; step < 30; step++)
        await vi.advanceTimersByTimeAsync(3100)
      vi.useRealTimers()
      await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('One list of stations could not be read'))
      expect(wrapper.find('[role="status"]').text()).not.toContain('Still reading')
      expect(searchQueries.length).toBe(26)
    }
    finally {
      vi.useRealTimers()
    }
  })

  it('says that a list of stations could not be read, and leaves the pages to choose from', async () => {
    searchMode = 'fail'
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('could not be read'))
    // the list of the server is not there, the forecast's points, which the backend answers, are
    const headings = wrapper.findAll('[role="group"]').map(group => wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text())
    expect(headings).toContain('Stations: DWD forecast')
    expect(headings).not.toContain('Stations: NOAA GHCN daily')
  })

  it('looks only in the lists the settings choose: the forecast\'s points and GHCN daily by default, DWD\'s measuring stations not', async () => {
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-SCHONEFELD'))
    const headings = wrapper.findAll('[role="group"]').map(group => wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text())
    expect(headings.slice(0, 2)).toEqual(['Stations: DWD forecast', 'Stations: NOAA GHCN daily'])
    expect(headings).not.toContain('Stations: DWD measurements')
    // the server is told which of its lists, and the list of the measuring stations is not one of them
    expect(searchQueries).toEqual([{ q: 'berl', limit: '4', lists: 'ghcn' }])
  })

  it('asks the server for the measuring stations only once they are chosen, and not for a list that is turned off', async () => {
    chooseLists({ forecast: false, ghcn: false, measured: true })
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Berlin-Dahlem'))
    expect(searchQueries).toEqual([{ q: 'berl', limit: '4', lists: 'measured' }])
    // the backend is not asked for the forecast's points
    expect(stationQueries).toEqual([])
    const headings = wrapper.findAll('[role="group"]').map(group => wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text())
    expect(headings).toContain('Stations: DWD measurements')
    expect(headings).not.toContain('Stations: DWD forecast')
    expect(headings).not.toContain('Stations: NOAA GHCN daily')
  })

  it('asks nothing for a name where every list is turned off, and still offers the search of every network for an id', async () => {
    chooseLists({ forecast: false, ghcn: false, measured: false })
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('berl')
    await new Promise(resolve => setTimeout(resolve, 600))
    expect(searchQueries).toEqual([])
    expect(stationQueries).toEqual([])
    await input.setValue('10381')
    await vi.waitFor(() => expect(wrapper.findAll('[role="option"]').some(option => option.text().includes('Search all networks for 10381'))).toBe(true))
    await input.trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(idQueries).toEqual([{ wmo_id: '10381' }]))
    expect(searchQueries).toEqual([])
  })

  it('moves the active option with the arrow keys, round the ends', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    const options = () => wrapper.findAll('[role="option"]')
    await input.trigger('keydown', { key: 'ArrowDown' })
    expect(input.attributes('aria-activedescendant')).toBe(options()[1]!.attributes('id'))
    await input.trigger('keydown', { key: 'ArrowUp' })
    await input.trigger('keydown', { key: 'ArrowUp' })
    expect(input.attributes('aria-activedescendant')).toBe(options().at(-1)!.attributes('id'))
  })

  it('filters as one types, says how many it found, and is done on Enter', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('glos')
    const options = wrapper.findAll('[role="option"]')
    expect(options[0]!.text()).toContain('Glossary')
    expect(wrapper.find('[role="status"]').text()).toMatch(/^\d+ results?/)
    await input.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('done')).toHaveLength(1)
  })

  it('changes the theme', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('dark')
    const option = wrapper.findAll('[role="option"]').find(candidate => candidate.text().includes('Dark'))!
    await option.trigger('click')
    expect(useColorMode().preference).toBe('dark')
    useColorMode().preference = 'system'
  })

  it('finds a station by its name from three letters on, asking once the typing stops, the backend for the forecast\'s points and the server for GHCN daily', async () => {
    vi.useFakeTimers()
    try {
      const wrapper = await mountPalette()
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue('be')
      await vi.advanceTimersByTimeAsync(400)
      expect(searchQueries).toEqual([])
      expect(wrapper.find('[role="status"]').text()).toContain('Type three letters or more')
      await input.setValue('ber')
      await input.setValue('berl')
      await vi.advanceTimersByTimeAsync(400)
      vi.useRealTimers()
      await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
      expect(searchQueries).toEqual([{ q: 'berl', limit: '4', lists: 'ghcn' }])
      expect(stationQueries).toEqual(['berl'])
      expect(wrapper.text()).toContain('DWD · MOSMIX forecast · 10384')
    }
    finally {
      vi.useRealTimers()
    }
  })

  it('says so where nothing matches, and the field then controls no list', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('zzzqqq')
    expect(wrapper.text()).toContain('Nothing found')
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
    expect(input.attributes('aria-expanded')).toBe('false')
    expect(input.attributes('aria-controls')).toBeUndefined()
  })
})

// The words of the app, a position and the questions (GH-3790)
describe('the command palette finding the words of the app', () => {
  const groupOf = (wrapper: Awaited<ReturnType<typeof mountPalette>>, label: string) =>
    wrapper.findAll('[role="group"]').find(group => wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text() === label)
  const headings = (wrapper: Awaited<ReturnType<typeof mountPalette>>) =>
    wrapper.findAll('[role="group"]').map(group => wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text())
  const optionsOf = (group: DOMWrapper<Element> | undefined) => group?.findAll('[role="option"]') ?? []
  // the index of the pages is a chunk that is loaded when the search opens: the results come once it is there
  const typed = async (wrapper: Awaited<ReturnType<typeof mountPalette>>, text: string, until: string) => {
    await wrapper.find('input[role="combobox"]').setValue(text)
    await vi.waitFor(() => expect(wrapper.text()).toContain(until), { timeout: 5000 })
  }

  it('asks for the glossary when the search is opened, and once for the visit', async () => {
    const wrapper = await mountPalette()
    await vi.waitFor(() => expect(glossaryRequests).toBeGreaterThan(0))
    const asked = glossaryRequests
    // the next opening has it already
    const again = await mountPalette()
    await again.find('input[role="combobox"]').setValue('dew point')
    await vi.waitFor(() => expect(again.text()).toContain('Dew point (2 m)'))
    expect(glossaryRequests).toBe(asked)
    // the first open lists the pages and the actions: the words are for a text that is typed
    expect(headings(wrapper)).not.toContain('Glossary')
    expect(headings(wrapper)).not.toContain('Ask the weather')
  })

  it('finds an entry of "How weather is measured" and leads to it at its anchor', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'dew point', 'Humidity and dew point')
    const group = groupOf(wrapper, 'How weather is measured')!
    const option = optionsOf(group)[0]!
    expect(option.text()).toContain('Humidity and dew point')
    await option.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/measurement#humidity')
  })

  it('finds the glossary by the label the reader sees, the name and the description, and leads to the entry', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'dew point', 'Dew point (2 m)')
    const option = optionsOf(groupOf(wrapper, 'Glossary'))[0]!
    expect(option.text()).toContain('Dew point (2 m)')
    await option.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/glossary#temperature_dew_point_mean_2m')
  })

  it('shows a few results of a group with a last option that opens the page that has them all', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'units', 'Convert units')
    const group = groupOf(wrapper, 'Settings')!
    const options = optionsOf(group)
    // three settings and the way on, not the eighteen rows of the page
    expect(options).toHaveLength(4)
    expect(options.at(-1)!.text()).toMatch(/^\d+ more in Settings/)
    await options.at(-1)!.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/settings')
  })

  it('leads a setting to its own anchor', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'plain-language', 'Plain-language labels')
    await optionsOf(groupOf(wrapper, 'Settings'))[0]!.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/settings#settings-friendly-labels')
  })

  it('asks for the index of the documentation when the search is opened, and finds its pages and sections, English, page first, each at its anchor', async () => {
    const wrapper = await mountPalette()
    await vi.waitFor(() => expect(docsIndexRequests).toBeGreaterThan(0))
    // not before a word is typed: the first open lists the pages and actions
    expect(headings(wrapper)).not.toContain('Documentation')
    await typed(wrapper, 'docker', 'Docker Compose')
    const options = optionsOf(groupOf(wrapper, 'Documentation'))
    // the page whose title is the word, then the sections: the heading of the page above it carries the word as well
    expect(options.map(option => option.text())).toEqual([
      expect.stringContaining('Docker'),
      expect.stringContaining('Docker Compose'),
      expect.stringContaining('Docker'),
    ])
    expect(options[0]!.text()).toContain('The image and what it holds')
    expect(options[1]!.text()).toContain('Docker')
    // the words are the documentation's, which is English, and a screen reader is told so
    expect(options[1]!.findAll('[lang="en"]').length).toBeGreaterThan(0)
    await options[1]!.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/docs/usage/docker#docker-compose')
  })

  it('ranks a place on the same scale as the rest: one named as the text ties with the page and is first, one of another kind is below it', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'docker', 'Docker Compose')
    await vi.waitFor(() => expect(headings(wrapper)).toContain('Places'))
    // the district `Docker` is as good a match as the page `Docker` (1), and a tie is the order of the groups, which has places first
    expect(headings(wrapper).slice(0, 2)).toEqual(['Places', 'Documentation'])
    // the place that earned the group its rank is its first (Photon answered the river first)
    expect(optionsOf(groupOf(wrapper, 'Places'))[0]!.text()).toContain('Docker')
    expect(optionsOf(groupOf(wrapper, 'Places'))[0]!.text()).not.toContain('River')
    await wrapper.find('input[role="combobox"]').setValue('compact')
    await vi.waitFor(() => expect(headings(wrapper)).toContain('Places'))
    // a mountain of that name is no better than 0.3: the documentation, which has no page of the name, still has the place after it
    expect(headings(wrapper).indexOf('Places')).toBeGreaterThan(headings(wrapper).indexOf('Documentation'))
  })

  it('keeps a city first that answers under another name than the text, before a village that has it (GH-4867)', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'cologne', 'Köln')
    expect(optionsOf(groupOf(wrapper, 'Places')).map(option => option.text())).toEqual([expect.stringContaining('Köln'), expect.stringContaining('Cologne')])
  })

  it('asks for the index once for the visit, and does not hold the rest of the search for it', async () => {
    const wrapper = await mountPalette()
    await vi.waitFor(() => expect(docsIndexRequests).toBeGreaterThan(0))
    const asked = docsIndexRequests
    const again = await mountPalette()
    await typed(again, 'docker', 'Docker Compose')
    expect(docsIndexRequests).toBe(asked)
    expect(wrapper.exists()).toBe(true)
  })

  it('shows the groups with the best match first: the page of the documentation that is meant above the rest', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'interpolate', 'Interpolation & Summary')
    expect(headings(wrapper)[0]).toBe('Documentation')
    expect(optionsOf(groupOf(wrapper, 'Documentation'))[0]!.text()).toContain('Interpolation & Summary')
    // one option is the active one, which the field names (it stays where the reader was as the index arrives: the next test)
    expect(wrapper.findAll('[role="option"][aria-selected="true"]')).toHaveLength(1)
  })

  it('puts the action that the text names above any hit of the documentation, and Enter runs it', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'dark', 'Dark mode')
    expect(headings(wrapper)[0]).toBe('Appearance')
    const first = wrapper.find('[role="option"]')
    expect(first.text()).toBe('Dark')
    expect(first.attributes('aria-selected')).toBe('true')
    await wrapper.find('input[role="combobox"]').trigger('keydown', { key: 'Enter' })
    expect(useColorMode().preference).toBe('dark')
    expect(navigateTo).not.toHaveBeenCalled()
    useColorMode().preference = 'system'
  })

  it('puts a language by its name or by the word first as well', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'deutsch', 'Deutsch')
    expect(headings(wrapper)[0]).toBe('Language')
    await wrapper.find('input[role="combobox"]').setValue('language')
    await vi.waitFor(() => expect(headings(wrapper)[0]).toBe('Language'))
  })

  it('still offers the search of all networks for a code in lower case that the documentation mentions', async () => {
    // no station answers the code (the stand-in's answer, Berlin, is for every text): the offer follows once the stations have answered, which it did before only by showing early (GH-4821)
    chooseLists({ forecast: false })
    searchMode = 'none'
    const wrapper = await mountPalette()
    await vi.waitFor(() => expect(docsIndexRequests).toBeGreaterThan(0))
    await wrapper.find('input[role="combobox"]').setValue('eddh')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Search all networks for EDDH'))
    // the documentation's page that says it is shown too, and above the offer, which is below every group that answers: Enter is not taken for it
    await vi.waitFor(() => expect(headings(wrapper)).toContain('Documentation'))
    const order = headings(wrapper)
    expect(order).toContain('All networks')
    expect(order.indexOf('Documentation')).toBeLessThan(order.indexOf('All networks'))
    expect(order.at(-1)).toBe('All networks')
    expect(wrapper.find('[role="option"][aria-selected="true"]').text()).not.toContain('Search all networks')
    expect(wrapper.find('[role="option"]').text()).not.toContain('Search all networks')
  })

  it('gives the highlight to the best match where the index of the documentation arrives after the first results and the reader has not moved it', async () => {
    docsIndexHeld = true
    const wrapper = await mountPalette()
    await vi.waitFor(() => expect(docsIndexRequests).toBeGreaterThan(0))
    await wrapper.find('input[role="combobox"]').setValue('interpolate')
    // the entries of the pages of the app answer without it, and the first is the one on which the highlight is
    await vi.waitFor(() => expect(wrapper.findAll('[role="option"]').length).toBeGreaterThan(0))
    const before = wrapper.find('[role="option"][aria-selected="true"]').attributes('id')
    expect(headings(wrapper)).not.toContain('Documentation')
    releaseDocsIndex?.()
    // the page of the documentation is the best match: its group is first, and it is the highlight, which is what Enter takes
    await vi.waitFor(() => expect(headings(wrapper)[0]).toBe('Documentation'))
    const first = wrapper.find('[role="option"]')
    expect(first.attributes('id')).not.toBe(before)
    expect(first.text()).toContain('Interpolation & Summary')
    expect(first.attributes('aria-selected')).toBe('true')
    expect(wrapper.findAll('[role="option"][aria-selected="true"]')).toHaveLength(1)
    expect(wrapper.find('input[role="combobox"]').attributes('aria-activedescendant')).toBe(first.attributes('id'))
  })

  it('keeps the option the reader has moved to where the index of the documentation arrives after it, and puts its group in front', async () => {
    docsIndexHeld = true
    const wrapper = await mountPalette()
    await vi.waitFor(() => expect(docsIndexRequests).toBeGreaterThan(0))
    const input = wrapper.find('input[role="combobox"]')
    // a text with several options without the index: the glossary and the entry of "How weather is measured"
    await input.setValue('dew point')
    await vi.waitFor(() => expect(wrapper.findAll('[role="option"]').length).toBeGreaterThan(1))
    await input.trigger('keydown', { key: 'ArrowDown' })
    const chosen = wrapper.find('[role="option"][aria-selected="true"]')
    const before = chosen.attributes('id')
    expect(wrapper.find('[role="option"]').attributes('id')).not.toBe(before)
    releaseDocsIndex?.()
    await vi.waitFor(() => expect(headings(wrapper)).toContain('Documentation'))
    // the documentation is there (and, a page whose title is the text, may rank first), and the highlight is where the reader put it
    expect(wrapper.find('[role="option"][aria-selected="true"]').attributes('id')).toBe(before)
    expect(input.attributes('aria-activedescendant')).toBe(before)
  })

  // an id typed as an id (a WMO number, a WIGOS identifier, an ICAO code in capitals) is what the reader means: a page that only has it in its text comes after the
  // offer to search every network for it, however late the index of the documentation arrives (GH-5374)
  describe('an id typed in, and a documentation page that only mentions it', () => {
    const selected = (wrapper: Awaited<ReturnType<typeof mountPalette>>) => wrapper.find('[role="option"][aria-selected="true"]').text()

    it.each([
      ['10381', 'at once', 0],
      ['10381', 'late', 0],
      ['10381', 'after the offer was marked for a second', 1200],
      ['0-20000-0-10381', 'after the offer was marked for a second', 1200],
      ['EDDB', 'at once', 0],
      ['EDDB', 'after the offer was marked for a second', 1200],
    ])('keeps the offer for %s first and marked where the page arrives %s', async (id, arrives, wait) => {
      searchMode = 'none'
      noForecastStations = true
      docsIndexHeld = arrives !== 'at once'
      const wrapper = await mountPalette()
      await vi.waitFor(() => expect(docsIndexRequests).toBeGreaterThan(0))
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue(id)
      if (arrives !== 'at once') {
        await vi.waitFor(() => expect(selected(wrapper)).toContain(`Search all networks for ${id}`))
        expect(headings(wrapper)).not.toContain('Documentation')
        await new Promise(resolve => setTimeout(resolve, wait))
        releaseDocsIndex?.()
      }
      await vi.waitFor(() => expect(headings(wrapper)).toContain('Documentation'))
      expect(headings(wrapper).indexOf('All networks')).toBeLessThan(headings(wrapper).indexOf('Documentation'))
      expect(selected(wrapper)).toContain(`Search all networks for ${id}`)
      await input.trigger('keydown', { key: 'Enter' })
      expect(navigateTo).not.toHaveBeenCalled()
      await vi.waitFor(() => expect(idQueries).toHaveLength(1))
    })

    it('keeps the station that has the number, with its leading zero, before the page', async () => {
      noForecastStations = true
      const wrapper = await mountPalette()
      await wrapper.find('input[role="combobox"]').setValue('01048')
      await vi.waitFor(() => expect(headings(wrapper)).toContain('Documentation'))
      // a station of a list is the highlight, not the page
      await vi.waitFor(() => expect(selected(wrapper)).toContain('GHCN daily'))
      expect(headings(wrapper).indexOf('All networks')).toBeLessThan(headings(wrapper).indexOf('Documentation'))
    })

    it('gives the offer for a code the place of the page, above the weaker matches the page was above', async () => {
      // a station of the forecast that the backend names for the text, which ranks below the page
      searchMode = 'none'
      const wrapper = await mountPalette()
      await wrapper.find('input[role="combobox"]').setValue('EDDB')
      await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
      await vi.waitFor(() => expect(headings(wrapper)).toContain('Documentation'))
      expect(headings(wrapper).slice(0, 2)).toEqual(['All networks', 'Documentation'])
      expect(selected(wrapper)).toContain('Search all networks for EDDB')
    })

    it('leaves a page that the text names by its address above the offer for four capitals', async () => {
      searchMode = 'none'
      noForecastStations = true
      const wrapper = await mountPalette()
      await wrapper.find('input[role="combobox"]').setValue('DOCS')
      await vi.waitFor(() => expect(headings(wrapper)).toContain('Documentation'))
      expect(selected(wrapper)).toContain('Everything about it')
    })

    it('leaves a page whose title has the number above the offer', async () => {
      searchMode = 'none'
      noForecastStations = true
      const wrapper = await mountPalette()
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue('10999')
      await vi.waitFor(() => expect(selected(wrapper)).toContain('The station 10999'))
    })
  })

  it('starts at the first result again for a new text, whatever was highlighted for the one before', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'docker', 'Docker Compose')
    await wrapper.find('input[role="combobox"]').trigger('keydown', { key: 'ArrowDown' })
    await wrapper.find('input[role="combobox"]').setValue('compact')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Compact format'))
    expect(wrapper.find('[role="option"]').attributes('aria-selected')).toBe('true')
  })

  it('finds the group of the languages by the word `language` in the German interface as well, and the theme by `theme`', async () => {
    const { $i18n } = useNuxtApp()
    await $i18n.setLocale('de')
    try {
      const wrapper = await mountPalette()
      await typed(wrapper, 'language', 'Deutsch')
      expect(headings(wrapper)[0]).toBe('Sprache')
      await wrapper.find('input[role="combobox"]').setValue('sprache')
      await vi.waitFor(() => expect(headings(wrapper)[0]).toBe('Sprache'))
      await wrapper.find('input[role="combobox"]').setValue('theme')
      await vi.waitFor(() => expect(headings(wrapper)[0]).toBe('Darstellung'))
      // and a theme by its name in the language of the interface
      await wrapper.find('input[role="combobox"]').setValue('dunkel')
      await vi.waitFor(() => expect(headings(wrapper)[0]).toBe('Darstellung'))
      expect(wrapper.find('[role="option"]').text()).toBe('Dunkel')
    }
    finally {
      await $i18n.setLocale('en')
    }
  })

  it('leaves the documentation out where its index is not there, and finds the rest', async () => {
    docsIndexMissing = true
    const wrapper = await mountPalette()
    await typed(wrapper, 'dew point', 'Dew point (2 m)')
    expect(headings(wrapper)).not.toContain('Documentation')
    // a text only the documentation answers: nothing, said as nothing
    await wrapper.find('input[role="combobox"]').setValue('compose')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Nothing found'))
    expect(docsIndexRequests).toBeGreaterThan(0)
  })

  it('leads the more of the glossary to the glossary with what was typed', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'temperature', 'more in Glossary')
    const options = optionsOf(groupOf(wrapper, 'Glossary'))
    await options.at(-1)!.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/glossary?q=temperature')
  })

  it('finds the cards of About and Support among the pages of the project', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'donations', 'Support the project')
    const project = groupOf(wrapper, 'Project')!
    const card = optionsOf(project).find(option => option.text().includes('Support the project') && option.text().includes('donations'))!
    await (card).trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/support#support-donate')
  })

  it('finds the questions of Ask the weather and opens the question on the home page', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'rain', 'Will it rain')
    const group = groupOf(wrapper, 'Ask the weather')!
    const option = (optionsOf(group))[0]!
    expect(option.text()).toContain('rain')
    await option.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/?ask=rain')
  })

  it('shows a position that is typed as a place that leads to the map at that point, before everything else', async () => {
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('52.52, 13.40')
    await vi.waitFor(() => expect(headings(wrapper)).toContain('Place'))
    expect(headings(wrapper)[0]).toBe('Place')
    const option = optionsOf(groupOf(wrapper, 'Place'))
    expect(option).toHaveLength(1)
    expect(option[0]!.text()).toContain('52.5200, 13.4000')
    expect(option[0]!.text()).toContain('Show this point on the map')
    // it is the active one, so Enter takes it
    await wrapper.find('input[role="combobox"]').trigger('keydown', { key: 'Enter' })
    expect(navigateTo).toHaveBeenCalledWith('/map?lat=52.5200&lon=13.4000')
  })

  it('reads the hemisphere letters, and shows no place for a text that is no position', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('52°31\'N 13°24\'E')
    await vi.waitFor(() => expect(headings(wrapper)).toContain('Place'))
    expect(wrapper.text()).toContain('52.5167, 13.4000')
    await input.setValue('glossary')
    await vi.waitFor(() => expect(headings(wrapper)).not.toContain('Place'))
  })

  it('puts the group with the best match first: a tool that the text names, then the entry that is titled so, then the stations', async () => {
    chooseLists({ measured: true })
    const wrapper = await mountPalette()
    // a text that is a position, a forecast and a glossary word at once would be odd: the groups are by the best match, ties by GROUP_ORDER, held here by what a query gives
    await typed(wrapper, 'forecast', 'BERLIN-TEMPELHOF')
    await vi.waitFor(() => expect(headings(wrapper)).toContain('How weather is measured'))
    const order = headings(wrapper)
    // the tool is named by the text, so it is the best match; the stations the server found are ranked by how well their best line answers, below an entry whose title is the word
    expect(order.indexOf('Tools')).toBe(0)
    expect(order.indexOf('How weather is measured')).toBeLessThan(order.indexOf('Stations: DWD forecast'))
    for (const network of ['Stations: DWD forecast', 'Stations: DWD measurements', 'Stations: NOAA GHCN daily'])
      expect(order, network).toContain(network)
  })

  it('puts a page that its name finds before the words of the app that mention it, whenever the index of the words arrives', async () => {
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('glossary')
    // the page is there at once; the entries that say the word come when the index is there, and after it
    const pageFirst = () => wrapper.findAll('[role="group"]').find(group => group.text().includes('What each parameter measures'))
    expect(pageFirst()).toBeDefined()
    await vi.waitFor(() => expect(headings(wrapper)).toContain('How weather is measured'), { timeout: 5000 })
    const order = headings(wrapper)
    expect(order.indexOf('Reference')).toBeGreaterThan(-1)
    expect(order.indexOf('Reference')).toBeLessThan(order.indexOf('How weather is measured'))
  })

  it('says how many results each group has, in the live region', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'dew point', 'Humidity and dew point')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Dew point (2 m)'))
    const status = wrapper.find('[role="status"]').text()
    expect(status).toMatch(/^\d+ results?\. /)
    expect(status).toMatch(/How weather is measured: \d+/)
    expect(status).toMatch(/Glossary: \d+/)
  })

  it('names every group, so that a screen reader announces its heading', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'temperature', 'Glossary')
    for (const group of wrapper.findAll('[role="group"]'))
      expect(wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text(), group.html()).not.toBe('')
  })

  it('keeps the combobox pattern: one active option, which the field names, across the new groups', async () => {
    const wrapper = await mountPalette()
    await typed(wrapper, 'temperature', 'Glossary')
    const input = wrapper.find('input[role="combobox"]')
    const options = wrapper.findAll('[role="option"]')
    // the option the reader is on stays as the glossary arrives after the first results, so it is not necessarily the first of the list
    const selected = options.filter(option => option.attributes('aria-selected') === 'true')
    expect(selected).toHaveLength(1)
    const at = options.findIndex(option => option.attributes('id') === selected[0]!.attributes('id'))
    expect(input.attributes('aria-activedescendant')).toBe(options[at]!.attributes('id'))
    await input.trigger('keydown', { key: 'ArrowUp' })
    expect(input.attributes('aria-activedescendant')).toBe(options[(at - 1 + options.length) % options.length]!.attributes('id'))
  })
})

// The ids of WMO and ICAO, asked of every network on request (GH-3790, GH-4286)
describe('the command palette finding a station by its WMO, WIGOS or ICAO id', () => {
  const headings = (wrapper: Awaited<ReturnType<typeof mountPalette>>) =>
    wrapper.findAll('[role="group"]').map(group => wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text())
  const searchOption = (wrapper: Awaited<ReturnType<typeof mountPalette>>) =>
    wrapper.findAll('[role="option"]').find(option => option.text().includes('Search all networks for'))

  describe('the highlight on the offer of the search of every network (GH-4836)', () => {
    const selected = (wrapper: Awaited<ReturnType<typeof mountPalette>>) => wrapper.find('[role="option"][aria-selected="true"]').text()

    /** Types `eddh`, whose places are held back, and moves the highlight down to the offer, which is below the page of the documentation */
    async function onTheOffer() {
      chooseLists({ forecast: false })
      searchMode = 'none'
      placesMode = 'held'
      let release!: () => void
      placesGate = new Promise<void>((resolve) => {
        release = resolve
      })
      PLACES.eddh = [osmPlace('N9', 'Eddhausen', 'village', 'Deutschland', 50, 9), osmPlace('N10', 'Eddheim', 'village', 'Deutschland', 51, 9)]
      onTestFinished(() => {
        delete PLACES.eddh
      })
      const wrapper = await mountPalette()
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue('eddh')
      await vi.waitFor(() => expect(searchOption(wrapper)).toBeDefined(), { timeout: 5000 })
      await vi.waitFor(() => expect(placeQueries.at(-1)).toMatchObject({ q: 'eddh' }))
      for (let step = 0; step < 10 && !selected(wrapper).includes('Search all networks'); step++)
        await input.trigger('keydown', { key: 'ArrowDown' })
      expect(selected(wrapper)).toContain('Search all networks for EDDH')
      return { wrapper, input, release }
    }

    it('stays on it after Enter where it was the only result, never arrowed to', async () => {
      chooseLists({ forecast: false })
      searchMode = 'none'
      placesMode = 'held'
      idAnswer = 'fail'
      let release!: () => void
      placesGate = new Promise<void>((resolve) => {
        release = resolve
      })
      PLACES.zzqq = [osmPlace('N9', 'Zzqqhausen', 'village', 'Deutschland', 50, 9)]
      onTestFinished(() => {
        delete PLACES.zzqq
      })
      const wrapper = await mountPalette()
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue('zzqq')
      await vi.waitFor(() => expect(selected(wrapper)).toContain('Search all networks for ZZQQ'), { timeout: 5000 })
      await vi.waitFor(() => expect(placeQueries.at(-1)).toMatchObject({ q: 'zzqq' }))
      await input.trigger('keydown', { key: 'Enter' })
      release()
      await vi.waitFor(() => expect(wrapper.text()).toContain('Zzqqhausen'))
      expect(selected(wrapper)).not.toContain('Zzqqhausen')
    })

    it('stays on it after Enter, where places arrive above it, so that a second Enter searches again', async () => {
      idAnswer = 'fail'
      const { wrapper, input, release } = await onTheOffer()
      await input.trigger('keydown', { key: 'Enter' })
      await vi.waitFor(() => expect(idQueries).toHaveLength(1))
      releaseIds!()
      await vi.waitFor(() => expect(searchOption(wrapper)!.text()).toContain('failed'))
      release()
      await vi.waitFor(() => expect(wrapper.text()).toContain('Eddhausen'))
      expect(selected(wrapper)).toContain('Search all networks for EDDH')
      await input.trigger('keydown', { key: 'Enter' })
      await vi.waitFor(() => expect(idQueries).toHaveLength(2))
      releaseIds!()
    })

    it('goes to the first result where results that were not there arrive above an offer the reader has not chosen', async () => {
      const { wrapper, release } = await onTheOffer()
      release()
      await vi.waitFor(() => expect(wrapper.text()).toContain('Eddhausen'))
      // the best of them: the first option of the list
      expect(selected(wrapper)).toBe(wrapper.findAll('[role="option"]')[0]!.text())
      expect(selected(wrapper)).toContain('Eddh')
    })

    it('stays on it where the list is computed again with nothing new', async () => {
      const { wrapper, release } = await onTheOffer()
      // the places answer with none: the list is computed again, and the page of the documentation above the offer is nothing new
      delete PLACES.eddh
      release()
      await new Promise(resolve => setTimeout(resolve, 200))
      await flushPromises()
      expect(selected(wrapper)).toContain('Search all networks for EDDH')
    })
  })

  it('offers the search of all networks for a WMO number, a WIGOS identifier and an ICAO code, and asks nothing before it is chosen', async () => {
    // no station answers the code (the stand-in's answer, Berlin, is for every text): the offer follows once the stations have answered, which it did before only by showing early (GH-4821)
    chooseLists({ forecast: false })
    searchMode = 'none'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    for (const [typed, shown] of [['10381', '10381'], ['0-20000-0-10381', '0-20000-0-10381'], ['eddh', 'EDDH']]) {
      await input.setValue(typed)
      await vi.waitFor(() => expect(searchOption(wrapper)?.text()).toContain(`Search all networks for ${shown}`))
      expect(searchOption(wrapper)!.text()).toContain('Asks every provider that lists the id; takes a few seconds')
    }
    expect(idQueries).toEqual([])
    // a text that is no id has no such option
    await input.setValue('hamburg')
    await vi.waitFor(() => expect(searchOption(wrapper)).toBeUndefined())
  })

  it('runs it on Enter, keeps the search open and says it is searching, then lists the stations, each with its provider and network, and leads to the map or the Explorer', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('10381')
    await vi.waitFor(() => expect(searchOption(wrapper)).toBeDefined())
    // the option is the first one where no list has the number, and Enter takes it
    expect(wrapper.find('[role="option"][aria-selected="true"]').text()).toContain('Search all networks for 10381')
    await input.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('done')).toBeUndefined()
    await vi.waitFor(() => expect(idQueries).toEqual([{ wmo_id: '10381' }]))
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toBe('Searching all networks …'))
    expect(searchOption(wrapper)!.text()).toContain('Searching all networks …')
    releaseIds!()
    await vi.waitFor(() => expect(wrapper.text()).toContain('OSLO-BLINDERN'))
    const group = wrapper.findAll('[role="group"]').find(candidate => candidate.text().includes('OSLO-BLINDERN'))!
    expect(wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text()).toBe('Stations with 10381')
    const options = group.findAll('[role="option"]')
    // the ones that carry the number asked for come before the equivalent one
    expect(options.map(option => option.text())).toEqual([
      expect.stringContaining('Berlin-Dahlem (FU)'),
      expect.stringContaining('OSLO-BLINDERN'),
      expect.stringContaining('BERLIN-DAHLEM'),
    ])
    expect(options[0]!.text()).toContain('DWD · measurements · 00403')
    expect(options[1]!.text()).toContain('met.no · observation · SN18700 · opens the Explorer')
    expect(options[2]!.text()).toContain('NOAA · GHCN daily · GM000010381')
    // the first of them is the active one, and the search found what it was asked for: the live region counts it
    expect(wrapper.find('[role="option"][aria-selected="true"]').text()).toContain('Berlin-Dahlem (FU)')
    expect(wrapper.find('[role="status"]').text()).toContain('Stations with 10381: 3')
    await options[0]!.trigger('click')
    expect(navigateTo).toHaveBeenLastCalledWith('/map?layer=measured&station=00403')
    await options[2]!.trigger('click')
    expect(navigateTo).toHaveBeenLastCalledWith('/map?layer=ghcn&station=GM000010381')
    await options[1]!.trigger('click')
    expect(navigateTo.mock.lastCall![0]).toBe('/explorer?provider=metno&network=observation&resolution=hourly&dataset=temperature_air&mode=station&stations=SN18700')
  })

  it('does not take a word of four letters for an id: it is offered only where nothing else answers the word', async () => {
    // no station answers the code (the stand-in's answer, Berlin, is for every text): the offer follows once the stations have answered, which it did before only by showing early (GH-4821)
    chooseLists({ forecast: false })
    searchMode = 'none'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('wind')
    // the words of the app come when their index has loaded: they answer the word, and no search of every network is offered
    await vi.waitFor(() => expect(headings(wrapper)).toContain('How weather is measured'), { timeout: 5000 })
    expect(searchOption(wrapper)).toBeUndefined()
    // a theme is an answer as well
    await input.setValue('dark')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Dark'))
    expect(searchOption(wrapper)).toBeUndefined()
    // four letters that nothing answers are a code
    await input.setValue('eddh')
    await vi.waitFor(() => expect(searchOption(wrapper)?.text()).toContain('Search all networks for EDDH'))
  })

  it('offers the search of every network for the id as soon as nothing answers the text, whatever the groups of the text before still show (GH-4821)', async () => {
    // only the lists of the app's server: the forecast's points answer every text here
    chooseLists({ forecast: false })
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('bad tölz')
    await vi.waitFor(() => expect(headings(wrapper)).toContain('Places'))
    await vi.waitFor(() => expect(headings(wrapper)).toContain('Stations: NOAA GHCN daily'))
    // typed over: no station of any list answers `eddh`, and its places are on their way, so the groups of `bad tölz` are still listed, greyed
    searchMode = 'none'
    placesMode = 'held'
    let release!: () => void
    placesGate = new Promise<void>((resolve) => {
      release = resolve
    })
    await input.setValue('eddh')
    await vi.waitFor(() => expect(searchQueries.at(-1)).toMatchObject({ q: 'eddh' }))
    await vi.waitFor(() => expect(placeQueries.at(-1)).toMatchObject({ q: 'eddh' }))
    expect(wrapper.findAll('[role="option"]').find(option => option.text().includes('Bad Tölz'))?.attributes('aria-disabled')).toBe('true')
    await vi.waitFor(() => expect(searchOption(wrapper)?.text()).toContain('Search all networks for EDDH'), { timeout: 5000 })
    release()
  })

  it('does not offer four lower-case letters in the pause before the stations of the text are asked for, where the greyed groups of the text before are no answer (GH-4821)', async () => {
    chooseLists({ forecast: false })
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('bad tölz')
    await vi.waitFor(() => expect(headings(wrapper)).toContain('Stations: NOAA GHCN daily'))
    searchMode = 'none'
    await input.setValue('bonn')
    // nothing has been asked for `bonn` yet: the offer is not made until the stations have answered, and then it is
    while (!searchQueries.some(query => query.q === 'bonn')) {
      expect(searchOption(wrapper)).toBeUndefined()
      await new Promise(resolve => setTimeout(resolve, 20))
    }
    await vi.waitFor(() => expect(searchOption(wrapper)?.text()).toContain('Search all networks for BONN'), { timeout: 5000 })
  })

  it('does not offer four lower-case letters while a list of stations is still being read, which would show the offer and take it back', async () => {
    searchMode = 'pending-always'
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('eddh')
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('Still reading a list of stations'), { timeout: 5000 })
    expect(searchOption(wrapper)).toBeUndefined()
    // four capital letters are a code whatever is being read
    await wrapper.find('input[role="combobox"]').setValue('EDDH')
    await vi.waitFor(() => expect(searchOption(wrapper)?.text()).toContain('Search all networks for EDDH'))
  })

  it('offers it for four capital letters, which are a code as a word is not, after what the letters find, and Enter does not take it', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('WIND')
    await vi.waitFor(() => expect(headings(wrapper)).toContain('How weather is measured'), { timeout: 5000 })
    const options = wrapper.findAll('[role="option"]')
    expect(options[0]!.text()).not.toContain('Search all networks')
    expect(options.map(option => option.attributes('id')).indexOf(searchOption(wrapper)!.attributes('id'))).toBeGreaterThan(0)
    await input.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('done')).toHaveLength(1)
    expect(idQueries).toEqual([])
  })

  it('asks for a WIGOS identifier and an ICAO code by the parameter of their own', async () => {
    // no station answers the code (the stand-in's answer, Berlin, is for every text): the offer follows once the stations have answered, which it did before only by showing early (GH-4821)
    chooseLists({ forecast: false })
    searchMode = 'none'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('0-20000-0-10381')
    await vi.waitFor(() => expect(searchOption(wrapper)).toBeDefined())
    await input.trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(idQueries).toEqual([{ wigos_id: '0-20000-0-10381' }]))
    await input.setValue('eddh')
    // the offer for four letters follows what else is found (the documentation says the code too), so it is chosen, and Enter is not taken for it
    await vi.waitFor(() => expect(headings(wrapper)).toContain('All networks'))
    await searchOption(wrapper)!.trigger('click')
    await vi.waitFor(() => expect(idQueries.at(-1)).toEqual({ icao_id: 'EDDH' }))
  })

  it('gives the search up when something else is typed, and shows none of its stations for the next text', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('10381')
    await vi.waitFor(() => expect(searchOption(wrapper)).toBeDefined())
    await input.trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(idQueries).toHaveLength(1))
    await input.setValue('10382')
    await vi.waitFor(() => expect(searchOption(wrapper)!.text()).toContain('Search all networks for 10382'))
    // the first search is over: its answer arrives and is nobody's
    releaseIds!()
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(wrapper.text()).not.toContain('OSLO-BLINDERN')
    expect(searchOption(wrapper)!.text()).toContain('Asks every provider')
    expect(headings(wrapper)).toContain('All networks')
  })

  it('says where no network has the id, and where the search failed, and offers the search again', async () => {
    idAnswer = 'none'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('99999')
    await vi.waitFor(() => expect(searchOption(wrapper)).toBeDefined())
    await input.trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(idQueries).toHaveLength(1))
    releaseIds!()
    await vi.waitFor(() => expect(searchOption(wrapper)!.text()).toContain('No station of any network has 99999'))
    idAnswer = 'fail'
    await input.trigger('keydown', { key: 'Enter' })
    await vi.waitFor(() => expect(idQueries).toHaveLength(2))
    releaseIds!()
    await vi.waitFor(() => expect(searchOption(wrapper)!.text()).toContain('The search of all networks failed. Press Enter to try again'))
  })

  it('has no search of all networks in its place mode', async () => {
    const wrapper = await mountSuspended(AppCommandPalette, { attachTo: document.body, props: { mode: 'place' } })
    mounted.push(wrapper)
    await wrapper.find('input[role="combobox"]').setValue('10381')
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(wrapper.text()).not.toContain('Search all networks')
  })
})

// In its place mode the palette is the search of the place the home page's questions are about (GH-3518)
describe('the command palette as the search of a place', () => {
  async function mountPlaces() {
    const wrapper = await mountSuspended(AppCommandPalette, { attachTo: document.body, props: { mode: 'place' } })
    mounted.push(wrapper)
    return wrapper
  }

  it('is a combobox named for the place, with nothing to choose until a name is typed', async () => {
    const wrapper = await mountPlaces()
    const input = wrapper.find('input[role="combobox"]')
    expect(input.attributes('aria-label')).toBe('Choose a place')
    expect(input.attributes('placeholder')).toBe('The name of a town or weather station …')
    expect(input.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('Type the name of a town or weather station.')
    // none of the pages and settings of the search
    expect(wrapper.text()).not.toContain('Glossary')
  })

  it('finds the measuring stations by name from two letters on, leaves out one that stopped reporting, and makes the one chosen the place', async () => {
    vi.useFakeTimers()
    try {
      usePlace().place.value = DEFAULT_PLACE
      const wrapper = await mountPlaces()
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue('a')
      await vi.advanceTimersByTimeAsync(400)
      expect(stationQueries).toEqual([])
      await input.setValue('ar')
      await vi.advanceTimersByTimeAsync(400)
      vi.useRealTimers()
      await vi.waitFor(() => expect(wrapper.findAll('[role="option"]')).toHaveLength(1))
      expect(stationNetworks).toEqual(['dwd/observation'])
      const option = wrapper.find('[role="option"]')
      expect(option.text()).toContain('Arkona')
      expect(option.text()).toContain('Mecklenburg-Vorpommern')
      expect(wrapper.text()).not.toContain('Artern')
      expect(wrapper.find('[role="group"]').text()).toContain('Weather stations')

      await input.trigger('keydown', { key: 'Enter' })
      expect(usePlace().place.value).toMatchObject({ id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43 })
      expect(wrapper.emitted('place')![0]![0]).toMatchObject({ id: '00183' })
      expect(wrapper.emitted('done')).toHaveLength(1)
    }
    finally {
      vi.useRealTimers()
      usePlace().place.value = DEFAULT_PLACE
    }
  })

  it('takes no station of the text before where the text is typed over and Enter comes within the pause (GH-4775), and takes the one of the text once it is there', async () => {
    usePlace().place.value = DEFAULT_PLACE
    try {
      const wrapper = await mountPlaces()
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue('ark')
      await vi.waitFor(() => expect(wrapper.findAll('[role="option"]')).toHaveLength(1))
      expect(wrapper.find('[role="option"]').text()).toContain('Arkona')
      // typed over, and Enter before the pause is over: the list of `ark` is still there (it does not flicker), but it is not the answer to `dresden`
      await input.setValue('dresden')
      await input.trigger('keydown', { key: 'Enter' })
      expect(wrapper.find('[role="option"]').text()).toContain('Arkona')
      expect(wrapper.emitted('place')).toBeUndefined()
      expect(wrapper.emitted('done')).toBeUndefined()
      expect(usePlace().place.value).toEqual(DEFAULT_PLACE)
      // the answer of `dresden` is the choice (the stand-in has the same two stations for every text)
      await vi.waitFor(() => expect(stationQueries).toEqual(['ark', 'dresden']))
      await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('1 result'))
      await input.trigger('keydown', { key: 'Enter' })
      expect(wrapper.emitted('place')).toHaveLength(1)
    }
    finally {
      usePlace().place.value = DEFAULT_PLACE
    }
  })

  it('gives the search of the stations up after its deadline and says so, where the backend hangs: the greyed rows of the text before go (GH-4822)', async () => {
    usePlace().place.value = DEFAULT_PLACE
    const wrapper = await mountPlaces()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('ark')
    await vi.waitFor(() => expect(wrapper.findAll('[role="option"]')).toHaveLength(1))
    // the backend does not answer the next text: the rows of `ark` are greyed, and it is looked for
    hangStations = true
    // the deadline's timer is the test's to move: it is 15 s long
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'], shouldAdvanceTime: true })
    onTestFinished(() => {
      vi.useRealTimers()
    })
    await input.setValue('dresden')
    await vi.waitFor(() => expect(stationQueries).toEqual(['ark', 'dresden']))
    expect(wrapper.find('[role="option"]').attributes('aria-disabled')).toBe('true')
    expect(wrapper.find('[role="status"]').text()).toBe('Looking for places …')
    // the backend's first answer after a start has taken 5 s: it is waited for past that (GH-4909)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(wrapper.find('[role="status"]').text()).toBe('Looking for places …')
    // the deadline is the request's own; the stand-in answers only when it is let go, which is no answer of the request that was given up
    await vi.advanceTimersByTimeAsync(5_100)
    releaseStations?.()
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('could not be searched'), { timeout: 3000 })
    expect(wrapper.findAll('[role="option"]')).toHaveLength(0)
    expect(wrapper.text()).not.toContain('Arkona')
    // the next text asks again
    hangStations = false
    await input.setValue('ark')
    await vi.waitFor(() => expect(wrapper.findAll('[role="option"]')).toHaveLength(1))
  }, 15_000)

  it('greys a result of the text before and takes no click on it, as the pickers do', async () => {
    usePlace().place.value = DEFAULT_PLACE
    try {
      const wrapper = await mountPlaces()
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue('ark')
      await vi.waitFor(() => expect(wrapper.findAll('[role="option"]')).toHaveLength(1))
      expect(wrapper.find('[role="option"]').attributes('aria-disabled')).toBeUndefined()
      await input.setValue('dresden')
      const old = wrapper.find('[role="option"]')
      expect(old.attributes('aria-disabled')).toBe('true')
      // nor is it counted as a result of `dresden`: the text is being searched
      expect(wrapper.find('[role="status"]').text()).not.toContain('result')
      expect(wrapper.find('[role="status"]').text()).toBe('Looking for places …')
      await old.trigger('click')
      expect(wrapper.emitted('place')).toBeUndefined()
      // the answer of `dresden` is a choice again, by a click as by Enter
      await vi.waitFor(() => expect(wrapper.find('[role="option"]').attributes('aria-disabled')).toBeUndefined())
      await wrapper.find('[role="option"]').trigger('click')
      expect(wrapper.emitted('place')).toHaveLength(1)
    }
    finally {
      usePlace().place.value = DEFAULT_PLACE
    }
  })

  it('announces the hint, not the failure of the text before, once the text is too short again', async () => {
    failStations = true
    const wrapper = await mountPlaces()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('ar')
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('could not'), { timeout: 5000 })
    await input.setValue('a')
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toBe('Type the name of a town or weather station.'), { timeout: 5000 })
  })
})

describe('the command palette finding places by name', () => {
  /** The headings of the groups, in the order they are shown */
  const headingsOf = (wrapper: Awaited<ReturnType<typeof mountPalette>>) => wrapper.findAll('[role="group"]').map(group => wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text())

  it('shows the places OpenStreetMap has for a name as a group of their own, each with what it is and where it lies, before the stations', async () => {
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('bad tölz')
    await vi.waitFor(() => expect(headingsOf(wrapper)[0]).toBe('Places'))
    const group = wrapper.findAll('[role="group"]')[0]!
    const options = group.findAll('[role="option"]')
    expect(options.map(option => option.text())).toEqual(['Bad TölzTown · Bayern, Deutschland', 'Landkreis Bad Tölz-WolfratshausenCounty · Bayern, Deutschland'])
    // the stations are after them, in the order of the other groups
    await vi.waitFor(() => expect(headingsOf(wrapper)).toContain('Stations: DWD forecast'))
    expect(headingsOf(wrapper).slice(0, 2)).toEqual(['Places', 'Stations: DWD forecast'])
  })

  it('leads a place to the map at its point, which picks the nearest station there, in the way a position that is typed in does', async () => {
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('bad tölz')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Bayern, Deutschland'))
    await wrapper.findAll('[role="option"]').find(option => option.text().startsWith('Bad Tölz'))!.trigger('click')
    expect(navigateTo).toHaveBeenCalledWith('/map?lat=47.7614&lon=11.5583')
  })

  it('shows the credit of OpenStreetMap\'s licence and the name of the service with the places, as links, and none where there are no places', async () => {
    const wrapper = await mountPalette()
    expect(wrapper.find('[data-testid="places-credit"]').exists()).toBe(false)
    await wrapper.find('input[role="combobox"]').setValue('paris')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="places-credit"]').exists()).toBe(true))
    const credit = wrapper.find('[data-testid="places-credit"]')
    expect(credit.text()).toBe('© OpenStreetMap contributors (ODbL) · places via Photon')
    const links = credit.findAll('a')
    expect(links.map(link => [link.text(), link.attributes('href')])).toEqual([
      ['© OpenStreetMap contributors', 'https://www.openstreetmap.org/copyright'],
      ['ODbL', 'https://opendatacommons.org/licenses/odbl/1-0/'],
      ['Photon', 'https://photon.komoot.io'],
    ])
    for (const link of links) {
      expect(link.attributes('target')).toBe('_blank')
      expect(link.attributes('rel')).toBe('noopener noreferrer')
    }
    // the credit is outside the listbox, whose children are options and groups
    expect(wrapper.find('[role="listbox"]').find('[data-testid="places-credit"]').exists()).toBe(false)
    // and gone with the places
    await wrapper.find('input[role="combobox"]').setValue('zzz nothing')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="places-credit"]').exists()).toBe(false))
  })

  it('asks from three characters on, a moment after the last key, once, and in the language of the interface', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('ba')
    await new Promise(resolve => setTimeout(resolve, 600))
    expect(placeQueries).toEqual([])
    // keys in quick succession are one request, for the text they end in
    for (const text of ['bad', 'bad ', 'bad t', 'bad tö', 'bad tölz'])
      await input.setValue(text)
    await new Promise(resolve => setTimeout(resolve, 200))
    expect(placeQueries).toEqual([])
    await vi.waitFor(() => expect(placeQueries).toEqual([{ q: 'bad tölz', lang: 'en' }]))
    await new Promise(resolve => setTimeout(resolve, 200))
    expect(placeQueries).toHaveLength(1)
  })

  it('sends no position, whole or partial, and no text with fewer than three letters, each of which is waited for by itself', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    for (const text of ['52.5200, 13.4000', '47.76 N', '47.76 N 11.55', 'N 47.7 E', '47°45′N', '47°46\'N 11°33\'E', 'lat 47.7 lon 11.5', '47,7 N 11,5 O', 'A12', 'B 1', '10381', '0-20000-0-10381']) {
      await input.setValue(text)
      await new Promise(resolve => setTimeout(resolve, 450))
    }
    expect(placeQueries).toEqual([])
    // and a name with a number, an accent or a hyphen in it still goes
    await input.setValue('Saint-Étienne')
    await vi.waitFor(() => expect(placeQueries).toEqual([{ q: 'Saint-Étienne', lang: 'en' }]))
  }, 20_000)

  it('gives the highlight to the place that arrives above the stations, the best match, where the reader has not moved it: Enter takes it', async () => {
    placesMode = 'slow-first'
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('bad tölz')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
    expect(wrapper.find('[role="option"][aria-selected="true"]').text()).toContain('BERLIN-TEMPELHOF')
    // the places are asked for after the stations, and arrive after them: they lead the list, and are the best match
    await vi.waitFor(() => expect(releasePlaces).not.toBeNull())
    releasePlaces!()
    await vi.waitFor(() => expect(wrapper.findAll('[role="group"]')[0]!.text()).toContain('Bad Tölz'))
    const selected = wrapper.findAll('[role="option"]').filter(option => option.attributes('aria-selected') === 'true')
    expect(selected).toHaveLength(1)
    expect(selected[0]!.text()).toContain('Bad Tölz')
    expect(wrapper.find('input[role="combobox"]').attributes('aria-activedescendant')).toBe(selected[0]!.attributes('id'))
    await wrapper.find('input[role="combobox"]').trigger('keydown', { key: 'Enter' })
    expect(navigateTo).toHaveBeenCalledWith(expect.stringContaining('lat=47.7614'))
  })

  it('keeps the option the reader has moved to where the places arrive above it, so that an Enter pressed as they come takes what was highlighted', async () => {
    placesMode = 'slow-first'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('bad tölz')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
    await vi.waitFor(() => expect(wrapper.findAll('[role="option"]').length).toBeGreaterThan(1))
    await input.trigger('keydown', { key: 'ArrowDown' })
    const before = wrapper.find('[role="option"][aria-selected="true"]').text()
    await vi.waitFor(() => expect(releasePlaces).not.toBeNull())
    releasePlaces!()
    await vi.waitFor(() => expect(wrapper.findAll('[role="group"]')[0]!.text()).toContain('Bad Tölz'))
    const selected = wrapper.findAll('[role="option"]').filter(option => option.attributes('aria-selected') === 'true')
    expect(selected).toHaveLength(1)
    expect(selected[0]!.text()).toBe(before)
    expect(input.attributes('aria-activedescendant')).toBe(selected[0]!.attributes('id'))
  })

  it('keeps the mark on a row the reader has had the time to see, whatever arrives above it: Enter takes what was marked (GH-5306)', async () => {
    placesMode = 'slow-first'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('bad tölz')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
    await vi.waitFor(() => expect(releasePlaces).not.toBeNull())
    const before = wrapper.find('[role="option"][aria-selected="true"]').attributes('id')
    await new Promise(resolve => setTimeout(resolve, 1200))
    releasePlaces!()
    await vi.waitFor(() => expect(wrapper.findAll('[role="group"]')[0]!.text()).toContain('Bad Tölz'))
    const selected = wrapper.findAll('[role="option"]').filter(option => option.attributes('aria-selected') === 'true')
    expect(selected.map(option => option.attributes('id'))).toEqual([before])
    expect(input.attributes('aria-activedescendant')).toBe(before)
    await input.trigger('keydown', { key: 'Enter' })
    expect(navigateTo).not.toHaveBeenCalledWith(expect.stringContaining('lat=47.7614'))
  })

  it('lists below the rows a mouse is over what arrives then, and in the order of the best once it has left (GH-5306)', async () => {
    placesMode = 'slow-first'
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('bad tölz')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
    await vi.waitFor(() => expect(releasePlaces).not.toBeNull())
    const list = wrapper.find('[role="listbox"]')
    const rows = () => wrapper.findAll('[role="option"]').map(option => option.attributes('id'))
    await vi.waitFor(() => expect(wrapper.findAll('[role="option"][aria-disabled="true"]')).toHaveLength(0))
    const before = rows()
    await list.trigger('pointermove', { pointerType: 'mouse' })
    releasePlaces!()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Bad Tölz'))
    expect(rows().slice(0, before.length)).toEqual(before)
    await list.trigger('pointerleave')
    expect(wrapper.findAll('[role="group"]')[0]!.text()).toContain('Bad Tölz')
  })

  it('keeps the mark on a seen row where a space is then typed at the end of the text (GH-5306)', async () => {
    placesMode = 'slow-first'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('bad tölz')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
    await vi.waitFor(() => expect(releasePlaces).not.toBeNull())
    const before = wrapper.find('[role="option"][aria-selected="true"]').attributes('id')
    await new Promise(resolve => setTimeout(resolve, 1200))
    await input.setValue('bad tölz ')
    await new Promise(resolve => setTimeout(resolve, 400))
    releasePlaces!()
    await vi.waitFor(() => expect(wrapper.findAll('[role="group"]')[0]!.text()).toContain('Bad Tölz'))
    expect(wrapper.find('[role="option"][aria-selected="true"]').attributes('id')).toBe(before)
  })

  it('leaves the mark where "Show all" of the saved places was, which is on the first place it brought (GH-5306)', async () => {
    // saved as the app saves them: the palette reads the list anew from the browser as it opens (GH-5330)
    const saved = Array.from({ length: 9 }, (_, index) => useSavedPlaces().add({ kind: 'town', name: `Town ${index}`, region: null, latitude: 50 + index / 10, longitude: 10 }).entry!.id)
    try {
      const wrapper = await mountSuspended(AppCommandPalette, { attachTo: document.body, props: { mode: 'place' } })
      const input = wrapper.find('input[role="combobox"]')
      await vi.waitFor(() => expect(wrapper.text()).toContain('Show all'))
      await input.trigger('keydown', { key: 'ArrowUp' })
      expect(wrapper.find('[role="option"][aria-selected="true"]').text()).toContain('Show all')
      await input.trigger('keydown', { key: 'Enter' })
      await vi.waitFor(() => expect(wrapper.text()).toContain('Town 8'))
      expect(wrapper.find('[role="option"][aria-selected="true"]').text()).toContain('Town 5')
    }
    finally {
      saved.forEach(id => useSavedPlaces().remove(id))
    }
  })

  it('asks nothing again for a space at the end of the text, which would take the marked station of the lists from the reader (GH-5306)', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    const marked = () => wrapper.find('[role="option"][aria-selected="true"]')
    await input.setValue('berlin')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-SCHONEFELD'))
    for (let step = 0; step < 30 && !marked().text().includes('BERLIN-SCHONEFELD'); step++)
      await input.trigger('keydown', { key: 'ArrowDown' })
    const before = marked().attributes('id')
    const rows = wrapper.findAll('[role="option"]').map(option => option.attributes('id'))
    await input.setValue('berlin ')
    await new Promise(resolve => setTimeout(resolve, 600))
    expect(marked().attributes('id')).toBe(before)
    expect(wrapper.findAll('[role="option"]').map(option => option.attributes('id'))).toEqual(rows)
  })

  it.each([
    ['keeps in sight a marked row that was in sight', 20, 1],
    ['keeps in sight a marked row that ends a fraction of a pixel below the edge', 60.4, 1],
    ['does not scroll back to a marked row the reader has scrolled away from', 500, 0],
  ])('%s where rows arrive above it (GH-5306)', async (_name, rowTop, scrolls) => {
    placesMode = 'slow-first'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('bad tölz')
    await vi.waitFor(() => expect(wrapper.text()).toContain('BERLIN-TEMPELHOF'))
    await vi.waitFor(() => expect(releasePlaces).not.toBeNull())
    await input.trigger('keydown', { key: 'ArrowDown' })
    // no layout here: the list shows 0 to 100, and the rows stand where the case says
    const rect = vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      return (this.getAttribute('role') === 'listbox' ? { top: 0, bottom: 100 } : { top: rowTop, bottom: rowTop + 40 }) as DOMRect
    })
    const scrolled = vi.spyOn(Element.prototype, 'scrollIntoView')
    try {
      releasePlaces!()
      await vi.waitFor(() => expect(wrapper.findAll('[role="group"]')[0]!.text()).toContain('Bad Tölz'))
      await flushPromises()
      expect(scrolled).toHaveBeenCalledTimes(scrolls)
    }
    finally {
      rect.mockRestore()
      scrolled.mockRestore()
    }
  })

  it('does not show the answer for a text that a newer one has taken the place of, which arrives late', async () => {
    placesMode = 'slow-first'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('bad tölz')
    await vi.waitFor(() => expect(placeQueries).toHaveLength(1))
    await input.setValue('paris')
    await vi.waitFor(() => expect(placeQueries).toHaveLength(2))
    await vi.waitFor(() => expect(wrapper.text()).toContain('Île-de-France'))
    // the first answer is let go after the second was shown, and is not
    releasePlaces!()
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(wrapper.text()).toContain('Île-de-France')
    expect(wrapper.text()).not.toContain('Bad Tölz')
  })

  it('takes no place and no station of the text before where the text is typed over and Enter comes within the pause (GH-4775)', async () => {
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('bad tölz')
    await vi.waitFor(() => expect(headingsOf(wrapper)).toContain('Places'))
    await vi.waitFor(() => expect(headingsOf(wrapper)).toContain('Stations: DWD forecast'))
    // typed over, and Enter before the pause is over: the groups of `bad tölz` stay, and Enter takes none of them
    await input.setValue('paris')
    expect(headingsOf(wrapper)).toContain('Places')
    expect(wrapper.text()).toContain('Bad Tölz')
    await input.trigger('keydown', { key: 'Enter' })
    expect(navigateTo).not.toHaveBeenCalled()
    expect(wrapper.emitted('done')).toBeUndefined()
    // the places of `paris` come and lead the list; Enter takes the first of them
    await vi.waitFor(() => expect(wrapper.findAll('[role="group"]')[0]!.text()).toContain('Île-de-France'))
    await input.trigger('keydown', { key: 'Enter' })
    expect(navigateTo).toHaveBeenCalledWith(expect.stringContaining('lat=48.8566'))
  })

  it('says so in the live region where the places could not be searched, and leaves the stations and the pages', async () => {
    placesMode = 'fail'
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('Places could not be searched just now.'))
    expect(headingsOf(wrapper)).not.toContain('Places')
    expect(headingsOf(wrapper)).toContain('Stations: DWD forecast')
    // the next text asks again, and is answered
    placesMode = 'answer'
    await wrapper.find('input[role="combobox"]').setValue('paris')
    await vi.waitFor(() => expect(headingsOf(wrapper)).toContain('Places'))
    expect(wrapper.find('[role="status"]').text()).not.toContain('Places could not be searched')
  })

  it('shows no group and asks no more where the server says the operator has switched the search of places off', async () => {
    placesMode = 'off'
    const wrapper = await mountPalette()
    const input = wrapper.find('input[role="combobox"]')
    await input.setValue('paris')
    await vi.waitFor(() => expect(placeQueries).toHaveLength(1))
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(headingsOf(wrapper)).not.toContain('Places')
    expect(wrapper.find('[data-testid="places-credit"]').exists()).toBe(false)
    // nothing about it in the live region: it is no failure
    expect(wrapper.find('[role="status"]').text()).not.toContain('Places could not')
    await input.setValue('bad tölz')
    await new Promise(resolve => setTimeout(resolve, 700))
    expect(placeQueries).toHaveLength(1)
  })

  it('counts the places in the live region, with the number of each group, and keeps one active option of the combobox', async () => {
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('paris')
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('Places: 2'))
    const options = wrapper.findAll('[role="option"]')
    expect(options.filter(option => option.attributes('aria-selected') === 'true')).toHaveLength(1)
    // the places are named by their heading for a screen reader
    const group = wrapper.findAll('[role="group"]')[0]!
    expect(wrapper.find(`[id="${group.attributes('aria-labelledby')}"]`).text()).toBe('Places')
  })

  // the place mode of "Ask the weather" (GH-3791): the places are the towns the questions can be about, before the stations
  describe('in the place mode of "Ask the weather"', () => {
    async function mountPlaceMode() {
      const wrapper = await mountSuspended(AppCommandPalette, { attachTo: document.body, props: { mode: 'place' } })
      mounted.push(wrapper)
      return wrapper
    }

    it('finds towns by their name by the same rules as the search: from three letters, after a pause, never a position', async () => {
      const wrapper = await mountPlaceMode()
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue('pa')
      await new Promise(resolve => setTimeout(resolve, 600))
      expect(placeQueries).toEqual([])
      await input.setValue('47.76 N 11.55')
      await new Promise(resolve => setTimeout(resolve, 600))
      expect(placeQueries).toEqual([])
      await input.setValue('paris')
      await vi.waitFor(() => expect(placeQueries).toEqual([{ q: 'paris', lang: 'en' }]))
      await vi.waitFor(() => expect(wrapper.findAll('[role="group"]')[0]!.text()).toContain('Paris'))
      expect(wrapper.findAll('[role="group"]')[0]!.attributes('aria-labelledby')).toBeTruthy()
      // with the credit the licence asks for
      expect(wrapper.find('[data-testid="places-credit"]').exists()).toBe(true)
    })

    it('hands the town chosen to the page and leaves the place as it was, which the page makes of it with its nearest station', async () => {
      usePlace().place.value = DEFAULT_PLACE
      const wrapper = await mountPlaceMode()
      const input = wrapper.find('input[role="combobox"]')
      await input.setValue('bad tölz')
      await vi.waitFor(() => expect(wrapper.find('[role="option"]').exists()).toBe(true))
      await vi.waitFor(() => expect(wrapper.find('[role="option"]').text()).toContain('Bad Tölz'))
      // a click on it: the option the reader is on stays that one where the places arrive after the stations, as in the search
      await wrapper.find('[role="option"]').trigger('click')
      expect(wrapper.emitted('town')![0]![0]).toMatchObject({ id: 'N240109189', name: 'Bad Tölz', latitude: 47.7614, longitude: 11.5583 })
      expect(wrapper.emitted('place')).toBeUndefined()
      expect(wrapper.emitted('done')).toHaveLength(1)
      // no navigation: the town is the place of the questions, not a point of the map
      expect(navigateTo).not.toHaveBeenCalled()
      expect(usePlace().place.value).toEqual(DEFAULT_PLACE)
    })

    it('says in the live region where the places could not be searched, and keeps the stations', async () => {
      placesMode = 'fail'
      const wrapper = await mountPlaceMode()
      await wrapper.find('input[role="combobox"]').setValue('arkona')
      await vi.waitFor(() => expect(wrapper.find('[role="status"]').text()).toContain('Places could not be searched just now'))
      expect(wrapper.find('[role="option"]').text()).toContain('Arkona')
    })

    it('shows no town and asks no more where the operator has switched the search of places off', async () => {
      placesMode = 'off'
      const wrapper = await mountPlaceMode()
      await wrapper.find('input[role="combobox"]').setValue('paris')
      await vi.waitFor(() => expect(placeQueries).toHaveLength(1))
      await new Promise(resolve => setTimeout(resolve, 100))
      expect(wrapper.find('[data-testid="places-credit"]').exists()).toBe(false)
      // a second text asks nobody: the server has said so once
      await wrapper.find('input[role="combobox"]').setValue('bad tölz')
      await new Promise(resolve => setTimeout(resolve, 700))
      expect(placeQueries).toHaveLength(1)
    })
  })
})

describe('a saved place and the result it stands for (GH-5325)', () => {
  const toelz = { kind: 'town' as const, name: 'Bad Tölz', region: 'Bayern, Deutschland', latitude: 47.7614, longitude: 11.5583 }
  const dahlem = { kind: 'station' as const, name: 'Berlin-Dahlem (FU)', region: null, latitude: 52.45, longitude: 13.3, station: { provider: 'dwd', network: 'observation', id: '00403' } }
  const saved: string[] = []
  const save = (place: typeof toelz | typeof dahlem) => saved.push(useSavedPlaces().add(place).entry!.id)
  afterEach(() => {
    saved.splice(0).forEach(id => useSavedPlaces().remove(id))
  })
  const labels = (wrapper: Awaited<ReturnType<typeof mountPalette>>) => wrapper.findAll('[role="option"] .font-semibold').map(label => label.text())

  it('lists a saved town once in the search and in the place mode, and the other places as they were', async () => {
    save(toelz)
    for (const mode of ['search', 'place'] as const) {
      const wrapper = await mountSuspended(AppCommandPalette, { attachTo: document.body, props: { mode } })
      mounted.push(wrapper)
      await wrapper.find('input[role="combobox"]').setValue('bad t')
      await vi.waitFor(() => expect(wrapper.text()).toContain('Landkreis Bad Tölz-Wolfratshausen'))
      expect(labels(wrapper).filter(label => label.endsWith('Bad Tölz'))).toEqual(['Saved place, Bad Tölz'])
    }
  })

  it('lists a saved station once in the search', async () => {
    chooseLists({ measured: true })
    save(dahlem)
    const wrapper = await mountPalette()
    await wrapper.find('input[role="combobox"]').setValue('berl')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Berlin-Marzahn'))
    expect(labels(wrapper).filter(label => label.includes('Berlin-Dahlem'))).toEqual(['Saved place, Berlin-Dahlem (FU)'])
  })
})
