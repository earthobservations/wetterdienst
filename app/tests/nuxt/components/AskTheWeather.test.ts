import type { H3Event } from 'h3'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { setHeader, setResponseStatus } from 'h3'
import { DateTime } from 'luxon'
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtData, clearNuxtState } from '#app'
import { useSettings } from '#imports'
import AppCommandPalette from '~/components/AppCommandPalette.vue'
import AskTheWeather from '~/components/AskTheWeather.vue'
import { DEFAULT_PLACE } from '~/composables/usePlace'
import { CATALOGUE_TIMEOUT_MS } from '~/utils/within-deadline'
import { dayValues, KIEL_MOSMIX, rainValues, summerValues } from '../../e2e/accessibility/ask-backend'
import { alertsAnswer, emptyAlerts } from '../../helpers/warnings-answer'
import { providersAnswer } from '../fixtures/providers'

// Ask the weather (GH-3518): the suggestions of the home page as buttons that are pressed or not, the answer under
// them with its live region, the chart and the way into the tool, and the place the questions are about. The
// backend is the accessibility spec's answers (tests/e2e/accessibility/ask-backend.ts); the rules that turn them
// into a verdict are held by tests/unit/answers.test.ts.

const requests: Array<{ path: string, query: URLSearchParams }> = []
let failValues = false
function record(event: H3Event, path: string) {
  const query = new URL(event.path, 'http://localhost').searchParams
  requests.push({ path, query })
  return query
}
// the first request for the providers fails (a 404 is not retried) where a test asks it to, so that the
// download question has to ask for them itself
let failFirstProviders = false
registerEndpoint('/api/providers', (event) => {
  record(event, 'providers')
  if (failFirstProviders) {
    failFirstProviders = false
    setResponseStatus(event, 404)
    return { type: 'urn:wetterdienst:problem:not-found', title: 'Not Found', status: 404, detail: 'Not Found' }
  }
  return providersAnswer()
})
// DWD's weather warnings (GH-4295): the snapshot of the fixture, or a quiet day's where a test asks for it
let quietSky = false
registerEndpoint('/api/alerts', (event) => {
  const query = record(event, 'alerts')
  return quietSky ? emptyAlerts() : alertsAnswer({ language: query.get('language') ?? 'en' })
})
// the station nearest to a position the reader gave (GH-3651): asked with `rank`, answered by the DWD observation list
const NEAREST = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 10, elevation: 11, start_timestamp: null, end_timestamp: null }
/** The nearest-station answer is held back until the test lets it go: a lookup that is on its way */
let holdNearest: Promise<void> | null = null
/** Every `/api/stations` read waits for the test where it asks */
let holdStations: Promise<void> | null = null
registerEndpoint('/api/stations', async (event) => {
  const query = record(event, 'stations')
  await holdStations
  if (holdNearest && query.get('rank'))
    await holdNearest
  if (query.get('rank') && query.get('network') === 'observation')
    return { stations: [NEAREST] }
  return { stations: query.get('network') === 'mosmix' ? [KIEL_MOSMIX] : [] }
})
// what the backend does with `unit_targets` (GH-3980): the values in the unit asked for, and each parameter's unit in the
// metadata. The fixtures are written in degrees Celsius, metres per second, millimetres and decimals
const FROM_CELSIUS: Record<string, [string, (value: number) => number]> = {
  degree_celsius: ['°C', value => value],
  degree_fahrenheit: ['°F', value => value * 1.8 + 32],
  degree_kelvin: ['K', value => value + 273.15],
}
const FROM_METERS_PER_SECOND: Record<string, [string, (value: number) => number]> = {
  meter_per_second: ['m/s', value => value],
  kilometer_per_hour: ['km/h', value => value * 3.6],
  knots: ['kn', value => value / (1852 / 3600)],
  beaufort: ['bft', value => (value / 0.836) ** (2 / 3)],
}
const FROM_MILLIMETERS: Record<string, [string, (value: number) => number]> = {
  millimeter: ['mm', value => value],
  liter_per_square_meter: ['l/m²', value => value],
}
const FROM_CENTIMETERS: Record<string, [string, (value: number) => number]> = {
  centimeter: ['cm', value => value],
  meter: ['m', value => value / 100],
  millimeter: ['mm', value => value * 10],
}
const FROM_HOURS: Record<string, [string, (value: number) => number]> = {
  hour: ['h', value => value],
  minute: ['min', value => value * 60],
  second: ['s', value => value * 3600],
}
const QUANTITIES: Record<string, [string, Record<string, [string, (value: number) => number]>]> = {
  temperature_air_max_2m: ['temperature', FROM_CELSIUS],
  temperature_air_min_2m: ['temperature', FROM_CELSIUS],
  precipitation_amount: ['precipitation', FROM_MILLIMETERS],
  snow_depth: ['length_short', FROM_CENTIMETERS],
  snow_depth_new: ['length_short', FROM_CENTIMETERS],
  sunshine_duration: ['duration', FROM_HOURS],
  temperature_air_mean_2m: ['temperature', FROM_CELSIUS],
  precipitation_amount_significant_weather_last_1h: ['precipitation', FROM_MILLIMETERS],
  wind_gust_max: ['speed', FROM_METERS_PER_SECOND],
  wind_speed_mean: ['speed', FROM_METERS_PER_SECOND],
}
function inUnits(values: Array<{ parameter: string, value: number | null }>, query: URLSearchParams) {
  const targets = JSON.parse(query.get('unit_targets') ?? '{}') as Record<string, string>
  const convert = query.get('convert_units') !== 'false'
  const conversion = (parameter: string) => {
    const [quantity, units] = QUANTITIES[parameter] ?? []
    return units && convert ? units[targets[quantity!] ?? Object.keys(units)[0]!]! : units ? Object.values(units)[0]! : undefined
  }
  const unitOf: Record<string, string> = {}
  const converted = values.map((row) => {
    const unit = conversion(row.parameter)
    if (unit)
      unitOf[row.parameter] = unit[0]
    return unit && row.value !== null ? { ...row, value: unit[1](row.value) } : row
  })
  const parameters = [...new Set(values.map(row => row.parameter))].map(name => ({ name, unit: 'unit', unit_symbol: unitOf[name] ?? ('-') }))
  return { values: converted, metadata: { parameters } }
}
// an answer of the values that waits for the test where it asks (a request to hold)
let flatRecord = false
// the winters of a young record: only the last four
let onlyYoungWinter = false
let holdValues: Promise<void> | null = null
// the speed unit of the only requests to hold, where the test holds those of one unit and lets the others through
let holdOnlySpeed: string | null = null
registerEndpoint('/api/values', async (event) => {
  const query = record(event, 'values')
  if (failValues) {
    setResponseStatus(event, 422)
    return { type: 'urn:wetterdienst:problem:invalid-request', title: 'Unprocessable', status: 422, detail: 'The request could not be processed.' }
  }
  if (!holdOnlySpeed || JSON.parse(query.get('unit_targets') ?? '{}').speed === holdOnlySpeed)
    await holdValues
  const station = query.get('stations') ?? ''
  const parameters = query.get('parameters') ?? ''
  if (query.get('network') === 'mosmix')
    return inUnits(rainValues(station), query)
  // a record of flat 10 degrees with a summer of 12: every normal gives the same verdict sentence
  const young = (rows: ReturnType<typeof summerValues>) => onlyYoungWinter ? rows.filter(row => !(/-(?:12|01|02)-/.test(row.timestamp) && row.timestamp < '2022')) : rows
  const monthly = () => flatRecord ? summerValues(station).map(row => ({ ...row, value: row.timestamp.startsWith('2026-0') && /-0[3-8]-/.test(row.timestamp) ? 12 : 10 })) : young(summerValues(station))
  return inUnits(parameters.startsWith('monthly/') ? monthly() : dayValues(station, query.get('timestamp')), query)
})
function coverage() {
  return {
    metadata: { api_version: '1', schema_version: '1', warnings: [] },
    resolutions: {
      hourly: { description: null, datasets: { temperature_air: { description: null, parameters: [{ name: 'temperature_air_mean_2m', name_original: 'tt_tu', unit_type: 'temperature', unit: 'degree_celsius', description: '' }] } } },
    },
  }
}
// the networks that have no hourly resolution answer the 404 of a resolution the network lacks
let withoutHourly: string[] = []
// the networks whose coverage the backend refuses (a 503 that asks for 30 s, which is not asked again): no answer about the network at all (GH-4964)
let refusedCoverage: string[] = []
registerEndpoint('/api/coverage', (event) => {
  const query = record(event, 'coverage')
  if (refusedCoverage.includes(`${query.get('provider')}/${query.get('network')}`)) {
    setHeader(event, 'retry-after', 30)
    setResponseStatus(event, 503)
    return { type: 'urn:wetterdienst:problem:unavailable', title: 'Service Unavailable', status: 503, detail: 'The server is busy.' }
  }
  if (withoutHourly.includes(`${query.get('provider')}/${query.get('network')}`)) {
    setResponseStatus(event, 404)
    return { type: 'urn:wetterdienst:problem:not-found', title: 'Not Found', status: 404, detail: 'Resolution \'hourly\' not found.' }
  }
  return coverage()
})

/** What the day question asks the backend to convert to: one target for each quantity it reads (the sunshine always in hours) */
const DAY_TARGETS = { speed: 'meter_per_second', precipitation: 'millimeter', temperature: 'degree_celsius', length_short: 'centimeter', duration: 'hour' }

// The calendar is held (GH-4561): the questions open on the season completed most recently, which changes on 1 September,
// 1 December, 1 March and 1 June, and the fixtures (the last season's mean, the 2026 summer of the flat record, the
// days of December 2025) are those of this day. 22 November 2026 is a day on which the summer is the latest over; only
// the clock is faked, so that the timers of the waits stay real.
const TODAY = '2026-11-22T12:00:00Z'
function holdClock(at = TODAY) {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(at))
}

const mounted: Array<{ unmount: () => void }> = []
/** What a press on a saved entry in the place dialog hands to the page (GH-5325) */
async function chooseSaved(wrapper: Awaited<ReturnType<typeof mountAsk>>, entry: Record<string, unknown>) {
  await wrapper.find('[data-testid="place-button"]').trigger('click')
  await vi.waitFor(() => expect(wrapper.findComponent(AppCommandPalette).exists()).toBe(true))
  wrapper.findComponent(AppCommandPalette).vm.$emit('saved', entry)
}

async function mountAsk(route = '/') {
  const wrapper = await mountSuspended(AskTheWeather, { attachTo: document.body, route })
  mounted.push(wrapper)
  return wrapper
}
const chip = (wrapper: Awaited<ReturnType<typeof mountAsk>>, id: string) => wrapper.find(`[data-testid="question-${id}"]`)
const verdict = (wrapper: Awaited<ReturnType<typeof mountAsk>>) => wrapper.find('[data-testid="answer-verdict"]')
const asked = (path: string) => requests.filter(request => request.path === path)

beforeEach(() => {
  holdClock()
  failValues = false
  failFirstProviders = false
  quietSky = false
  withoutHourly = []
  refusedCoverage = []
  usePlace().place.value = DEFAULT_PLACE
  useState('saved-places').value = { places: [], defaultId: null }
})
afterEach(() => {
  vi.useRealTimers()
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  clearNuxtData()
  // the services found for the visit are kept, and the next test is another visit
  clearNuxtState('download-sources')
  requests.length = 0
  holdValues = null
  holdStations = null
  holdOnlySpeed = null
  flatRecord = false
  onlyYoungWinter = false
  Object.assign(useSettings().settings.value, { convertUnits: true })
  Object.assign(useSettings().settings.value.units, { temperature: 'degree_celsius', speed: 'meter_per_second', precipitation: 'millimeter' })
})

describe('the question about DWD\'s warnings (GH-4295)', () => {
  it('says that DWD has warnings for the place, quotes each in DWD\'s own words and counts what has no area, without rating any', async () => {
    const wrapper = await mountAsk()
    await chip(wrapper, 'warnings').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Yes. DWD has warnings for Kiel-Holtenau.'))
    // the English product, the whole snapshot of the community product
    expect(asked('alerts')[0]!.query.get('language')).toBe('en')
    expect(asked('alerts')[0]!.query.get('granularity')).toBe('community')
    const quotes = wrapper.findAll('[data-testid="answer-quote"]')
    expect(quotes).toHaveLength(1)
    expect(quotes[0]!.find('h4').text()).toBe('wind gusts')
    expect(quotes[0]!.text()).toContain('Level 2 of 4 · Marked weather warning · In force')
    expect(quotes[0]!.text()).toContain('Official WARNING of WIND GUSTS')
    expect(quotes[0]!.text()).toContain('Single branches may fall. Beware of falling objects.')
    // the words are DWD's, in its language
    expect(quotes[0]!.find('.answer-quote-text').attributes('lang')).toBe('en')
    // the disclosure: whose words they are, what could not be matched, when it was asked
    const small = wrapper.text()
    expect(small).toContain('These are DWD\'s own words. wetterdienst does not rate, shorten or reword them.')
    expect(small).toContain('Further warnings that name only an area (the sea, a coast), 1 in all, cannot be matched to Kiel-Holtenau.')
    expect(wrapper.find('[data-testid="provider-credit"]').exists()).toBe(true)
    // the way into the map, with the warnings on at the place
    expect(wrapper.find('[data-testid="answer-actions"] a').attributes('href')).toBe('/map?warnings=1&lat=54.3776&lon=10.1424')
    expect(wrapper.find('[data-testid="explanation-button"]').exists()).toBe(true)
  })

  it('says that no warning of DWD has an area with the place on a quiet day, and no more than that', async () => {
    quietSky = true
    const wrapper = await mountAsk()
    await chip(wrapper, 'warnings').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('No. No warning of DWD has an area that contains Kiel-Holtenau at the moment.'))
    expect(wrapper.findAll('[data-testid="answer-quote"]')).toHaveLength(0)
    expect(wrapper.find('[data-testid="answer-status"]').text()).toContain('No. No warning of DWD')
  })

  it('says plainly that no warnings source covers a place outside Germany, and asks nothing for it', async () => {
    usePlace().place.value = { id: '01001', name: 'JAN MAYEN', latitude: 70.93, longitude: -8.67, region: null }
    const wrapper = await mountAsk()
    await chip(wrapper, 'warnings').trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('DWD\'s warnings cover Germany only. No warnings source covers JAN MAYEN.'))
    expect(asked('alerts')).toHaveLength(0)
  })
})

describe('the suggestions', () => {
  it('are a list of buttons that are none of them pressed, and nothing is asked of the backend until one is', async () => {
    const wrapper = await mountAsk()
    const list = wrapper.find('[data-testid="questions"]')
    expect(list.element.tagName).toBe('UL')
    expect(list.attributes('aria-label')).toBe('Questions')
    const buttons = list.findAll('li > button')
    expect(buttons).toHaveLength(5)
    expect(buttons.map(button => button.attributes('aria-pressed'))).toEqual(['false', 'false', 'false', 'false', 'false'])
    expect(buttons.map(button => button.attributes('type'))).toEqual(['button', 'button', 'button', 'button', 'button'])
    expect(buttons[0]!.text()).toBe('Will it rain in Kiel-Holtenau tomorrow?')
    // the question opens on the season completed most recently: on 22 November the summer
    expect(buttons[1]!.text()).toBe('Was last summer hotter than usual here?')
    expect(buttons[3]!.text()).toBe('Are there warnings here?')
    expect(buttons[4]!.text()).toBe('Where can I download hourly temperatures?')
    expect(wrapper.find('[data-testid="ask-idle"]').text()).toBe('Pick a question and it is answered here, from live data.')
    expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)
    expect(requests).toEqual([])
  })

  // from 1 December the autumn is the latest season over (the first day of the next season is the turn, in UTC)
  it.each([
    ['2026-11-30T23:59:00Z', 'summer', 'hotter'],
    ['2026-12-01T00:00:00Z', 'autumn', 'warmer'],
    ['2027-03-01T00:00:00Z', 'winter', 'colder'],
  ])('open on the season completed most recently, as of %s: %s', async (at, season, comparison) => {
    holdClock(at)
    const wrapper = await mountAsk()
    expect(chip(wrapper, 'season').text()).toBe(`Was last ${season} ${comparison} than usual here?`)
  })

  it('carry no colour of a tile: the tiles are the tools\' marks, and only the links into the tools have one', async () => {
    const wrapper = await mountAsk()
    expect(wrapper.find('[data-testid="questions"] .tile').exists()).toBe(false)
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    // the monthly means open the Explorer (rain blue), the stripes the stripes (coral)
    const tiles = wrapper.findAll('[data-testid="answer-actions"] .tile').map(tile => tile.classes().find(name => name.startsWith('tile-') && name !== 'tile'))
    expect(tiles).toEqual(['tile-rain', 'tile-heat'])
  })

  it('answer the rain question from the forecast nearest the place, say it in a live region, and lead into the forecast', async () => {
    const wrapper = await mountAsk()
    await chip(wrapper, 'rain').trigger('click')
    await vi.waitFor(() => expect(chip(wrapper, 'rain').attributes('aria-pressed')).toBe('true'))
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Yes, rain is likely.'))
    const status = wrapper.find('[data-testid="answer-status"]')
    expect(status.attributes('role')).toBe('status')
    expect(status.text()).toBe('Yes, rain is likely.')
    const answer = wrapper.find('[data-testid="answer"]')
    expect(answer.find('h3').text()).toBe('Will it rain in Kiel-Holtenau tomorrow?')
    expect(answer.text()).toContain('Forecast for KIEL-HOLTENAU, the forecast point nearest to Kiel-Holtenau (0.6 km away).')
    expect(answer.find('figure figcaption').text()).toBe('Rain per hour tomorrow, in mm')
    expect(answer.findAll('figure tbody tr')).toHaveLength(24)
    expect(answer.findAll('a').map(link => link.attributes('href'))).toContain('/meteogram?station=10046')
    // the position of the place was asked, then the values of that point
    expect(asked('stations')[0]!.query.get('latitude')).toBe(String(DEFAULT_PLACE.latitude))
    expect(asked('values')[0]!.query.get('stations')).toBe('10046')
  })

  it('answer the summer, wind and download questions', async () => {
    const wrapper = await mountAsk()
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toContain('warmer than usual'))
    expect(asked('values').at(-1)!.query.get('stations')).toBe('02564')

    await chip(wrapper, 'day').trigger('click')
    await vi.waitFor(() => expect(wrapper.find('#answer-day').exists()).toBe(true))
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    await vi.waitFor(() => expect(chip(wrapper, 'day').attributes('aria-pressed')).toBe('true'))
    expect(chip(wrapper, 'season').attributes('aria-pressed')).toBe('false')

    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toMatch(/^Weather services that publish hourly air temperature: \d+\.$/))
    // one link for each service the verdict counts, the place's own (DWD) first
    const links = wrapper.findAll('[data-testid="answer-sources"] a').map(link => link.attributes('href'))
    expect(verdict(wrapper).text()).toContain(`: ${links.length}.`)
    expect(links.length).toBeGreaterThan(0)
    expect(links[0]).toContain('/explorer?')
    expect(links[0]).toContain('provider=dwd')
    expect(links[0]).toContain('resolution=hourly')
    expect(links[0]).toContain('stations=02564')
  })

  // how each answer was worked out (GH-3764): a disclosure under it, whose region the button controls
  it('say under each answer how it was worked out, in a region that a button opens, with the numbers of the answer', async () => {
    const wrapper = await mountAsk()
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    const button = wrapper.find('[data-testid="explanation-button"]')
    const region = wrapper.find('[data-testid="explanation-region"]')
    expect(button.element.tagName).toBe('BUTTON')
    expect(button.attributes('type')).toBe('button')
    expect(button.text()).toBe('How was this worked out?')
    expect(button.attributes('aria-expanded')).toBe('false')
    expect(button.attributes('aria-controls')).toBe(region.attributes('id'))
    expect(region.attributes('role')).toBe('region')
    expect(region.attributes('aria-labelledby')).toBe(button.attributes('id'))
    expect(region.attributes('hidden')).toBeDefined()
    // the button is the only thing of the explanation in the heading that names it, and the answer's own credit is still there
    expect(wrapper.find('[data-testid="provider-credit-line"]').exists()).toBe(true)

    await button.trigger('click')
    expect(button.attributes('aria-expanded')).toBe('true')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="explanation-numbers"]').exists()).toBe(true))
    expect(region.attributes('hidden')).toBeUndefined()
    const numbers = wrapper.find('[data-testid="explanation-numbers"]').text()
    expect(numbers).toContain('Station: Kiel-Holtenau (02564)')
    expect(numbers).toMatch(/Compared with the summers of 1991 to 2020: the mean of 30 summers/)
    expect(numbers).toContain('Within 0.5 °C either way counts as usual.')
    // each rule is its source, linked to its entry of the works cited, or the mark that it is wetterdienst's own
    const rules = wrapper.findAll('[data-testid="explanation-rules"] > li')
    expect(rules.map(rule => rule.attributes('data-rule'))).toEqual(['season', 'winter-year', 'complete-months', 'only-over', 'season-mean', 'default-season', 'reference-choices', 'reference-default', 'default-normal', 'normal-mean', 'min-seasons', 'fallback-period', 'fallback-minimum', 'anomaly', 'usual-band', 'rank'])
    expect(rules.filter(rule => rule.attributes('data-own') !== undefined).map(rule => rule.attributes('data-rule'))).toEqual(['winter-year', 'only-over', 'default-season', 'default-normal', 'normal-mean', 'min-seasons', 'fallback-period', 'fallback-minimum', 'usual-band', 'rank'])
    expect(wrapper.findAll('[data-testid="own-mark"]')).toHaveLength(10)
    const season = rules[0]!
    expect(season.findAll('a').map(link => link.attributes('href'))).toEqual(['/methods#work-dwd-seasons', '/methods#work-dwd-summer'])
    // the data: the provider, the dataset, the licence the provider's terms give, and the same data in the Explorer
    const text = region.text()
    expect(text).toContain('monthly/climate_summary')
    expect(text).toContain('Creative Commons Attribution 4.0 International')
    expect(wrapper.find('[data-testid="explanation-explorer"]').attributes('href')).toContain('/explorer?mode=station&provider=dwd&network=observation&resolution=monthly&dataset=climate_summary&parameters=temperature_air_mean_2m&stations=02564')
    // the terms are the entries of "How weather is measured", not written twice
    expect(wrapper.findAll('[data-testid="explanation-terms"] a').map(link => link.attributes('href'))).toEqual(expect.arrayContaining(['/measurement#temperature', '/measurement#normals']))
    expect(wrapper.find('[data-testid="explanation-full"]').attributes('href')).toBe('/methods#season')

    await button.trigger('click')
    expect(button.attributes('aria-expanded')).toBe('false')
  })

  it('say it for the wind and the rain too, and for the list of services, which has no dataset to open', async () => {
    const wrapper = await mountAsk('/?ask=day&day=2025-12-26')
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    await wrapper.find('[data-testid="explanation-button"]').trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="explanation-numbers"]').exists()).toBe(true))
    expect(wrapper.find('[data-testid="explanation-numbers"]').text()).toContain('Strongest gust: 21.6 m/s, Beaufort force 9.')
    expect(wrapper.find('[data-testid="explanation-explorer"]').attributes('href')).toContain('parameters=wind_gust_max,wind_speed_mean')

    await chip(wrapper, 'rain').trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="explanation-button"]').exists()).toBe(true))
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Yes, rain is likely.'))
    await wrapper.find('[data-testid="explanation-button"]').trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="explanation-numbers"]').exists()).toBe(true))
    expect(wrapper.find('[data-testid="explanation-numbers"]').text()).toContain('Forecast point: KIEL-HOLTENAU (10046), 0.6 km from Kiel-Holtenau.')

    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toMatch(/^Weather services that publish hourly air temperature/))
    await wrapper.find('[data-testid="explanation-button"]').trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="explanation-numbers"]').exists()).toBe(true))
    expect(wrapper.find('[data-testid="explanation-explorer"]').exists()).toBe(false)
  })

  // what wetterdienst did to the data, directly under the credit line of the answer's values (GH-3799)
  it('say under the credit line what wetterdienst did to the data, and say none where the answer lists sources', async () => {
    const wrapper = await mountAsk()
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    const note = wrapper.find('[data-testid="processing-note"]')
    expect(note.element.tagName).toBe('P')
    expect(note.text()).toBe('Processed by wetterdienst: the provider\'s data was reshaped into a uniform table, and its units converted where they differ.')
    // the credit line is the paragraph before it
    const credit = note.element.previousElementSibling
    expect(credit?.tagName).toBe('P')
    expect(credit?.textContent?.trim()).toBeTruthy()
    // the credit is the one block every place uses (GH-4255): the provider's credit line and its licence as a link to its terms
    expect(wrapper.find('[data-testid="provider-credit-line"]').text()).toBe('Source: Deutscher Wetterdienst, Creative Commons Attribution 4.0 International')
    expect(wrapper.find('[data-testid="provider-credit-licence"]').attributes('href')).toBe('https://creativecommons.org/licenses/by/4.0/')
    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toMatch(/^Weather services that publish hourly air temperature/))
    expect(wrapper.find('[data-testid="processing-note"]').exists()).toBe(false)
  })

  it('ask for the list of providers themselves where it did not come, as the app does', async () => {
    failFirstProviders = true
    const wrapper = await mountAsk()
    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toMatch(/^Weather services that publish hourly air temperature: [1-9]\d*\.$/))

    // the first request failed, the question asked again, and then the coverage of each measurement network
    expect(asked('providers').length).toBeGreaterThanOrEqual(2)
    expect(asked('coverage').length).toBeGreaterThan(0)
  })

  it('leave out the networks that have no hourly resolution, which answer a 404, and count the others', async () => {
    withoutHourly = ['aemet/observation']
    const wrapper = await mountAsk()
    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Weather services that publish hourly air temperature: 2.'))

    // each measurement network of the list of providers was asked for its hourly resolution, the one without it too
    const networks = asked('coverage').map(request => `${request.query.get('provider')}/${request.query.get('network')}`).toSorted()
    expect(networks).toEqual(['aemet/observation', 'dwd/observation', 'metno/frost'])
    expect(asked('coverage').map(request => request.query.get('resolutions'))).toEqual(['hourly', 'hourly', 'hourly'])
    expect(wrapper.findAll('[data-testid="answer-sources"] a')).toHaveLength(2)
    expect(wrapper.find('[data-testid="answer-sources"]').text()).not.toContain('AEMET')
  })

  // a network that no answer came to is not a network with no hourly data (GH-4964): the list says it may be short of it, and says nothing where every network answered
  it('say under the list that not every network could be checked, where the coverage of one was refused', async () => {
    refusedCoverage = ['metno/frost']
    const wrapper = await mountAsk()
    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Weather services that publish hourly air temperature: 2.'))
    expect(wrapper.find('[data-testid="answer-note"]').text()).toBe('Not every network could be checked, so the list may be incomplete.')
    // no button for it: the list is what there is
    expect(wrapper.find('[data-testid="answer-note"]').findAll('button')).toHaveLength(0)
  })

  it('say nothing of it where the networks without hourly data answered a 404, which is an answer', async () => {
    withoutHourly = ['aemet/observation']
    const wrapper = await mountAsk()
    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Weather services that publish hourly air temperature: 2.'))
    expect(wrapper.find('[data-testid="answer-note"]').exists()).toBe(false)
  })

  it('do not say that no service publishes it where none could be found and a network could not be checked', async () => {
    withoutHourly = ['dwd/observation', 'metno/frost']
    refusedCoverage = ['aemet/observation']
    const wrapper = await mountAsk()
    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Not every network could be checked, so the list may be incomplete.'))
    expect(verdict(wrapper).exists()).toBe(false)
  })

  it('ask again for a list that was short of a network, at the next question, and keep the one that is whole', async () => {
    refusedCoverage = ['metno/frost']
    const wrapper = await mountAsk()
    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer-note"]').exists()).toBe(true))
    const first = asked('coverage').length
    // the network answers again: the next place, which asks the question again, has the whole list and no note
    refusedCoverage = []
    usePlace().setPlace({ id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43, region: 'Mecklenburg-Vorpommern' })
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Arkona'))
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Weather services that publish hourly air temperature: 3.'))
    expect(wrapper.find('[data-testid="answer-note"]').exists()).toBe(false)
    expect(asked('coverage').length).toBeGreaterThan(first)
    // now whole: kept for the visit
    const whole = asked('coverage').length
    usePlace().setPlace({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg' })
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Hamburg'))
    await vi.waitFor(() => expect(verdict(wrapper).text()).toMatch(/: \d+\.$/))
    expect(asked('coverage')).toHaveLength(whole)
  })

  it('look the services up once for the visit, not again for each place tried', async () => {
    const wrapper = await mountAsk()
    await chip(wrapper, 'download').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toMatch(/: \d+\.$/))
    const first = asked('coverage').length
    expect(first).toBeGreaterThan(0)

    usePlace().setPlace({ id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43, region: 'Mecklenburg-Vorpommern' })
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Arkona'))
    await vi.waitFor(() => expect(verdict(wrapper).text()).toMatch(/: \d+\.$/))

    expect(asked('coverage')).toHaveLength(first)
  })

  // the season and the reference period (GH-3764, step 2a): two labelled selects under the question's heading, beside its button
  describe('the season and the reference period', () => {
    const selectOf = (wrapper: Awaited<ReturnType<typeof mountAsk>>, param: string) => wrapper.find(`[data-testid="choice-${param}"]`)
    const optionsOf = (wrapper: Awaited<ReturnType<typeof mountAsk>>, param: string) => selectOf(wrapper, param).findAll('option').map(option => ({ value: option.attributes('value'), text: option.text(), disabled: option.attributes('disabled') !== undefined }))

    it('are two real selects with their labels, outside the question\'s button, which stays one pressed button', async () => {
      const wrapper = await mountAsk('/?ask=season&season=summer')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      for (const [param, label] of [['season', 'Season'], ['ref', 'Compared with']] as const) {
        const select = selectOf(wrapper, param)
        expect(select.element.tagName).toBe('SELECT')
        expect(wrapper.find(`label[for="${select.attributes('id')}"]`).text()).toBe(label)
        expect(select.element.closest('button')).toBeNull()
      }
      expect(chip(wrapper, 'season').attributes('aria-pressed')).toBe('true')
      expect(chip(wrapper, 'season').findAll('select')).toHaveLength(0)
      expect(optionsOf(wrapper, 'season').map(option => option.text)).toEqual(['Spring', 'Summer', 'Autumn', 'Winter'])
      expect((selectOf(wrapper, 'season').element as HTMLSelectElement).value).toBe('summer')
      expect(optionsOf(wrapper, 'ref').map(option => option.value)).toEqual(['1961-1990', '1971-2000', '1981-2010', '1991-2020'])
      expect((selectOf(wrapper, 'ref').element as HTMLSelectElement).value).toBe('1991-2020')
    })

    it('read the link, say the question and the answer for it, and name the season and the normal in the answer, the chart and the disclosure', async () => {
      const wrapper = await mountAsk('/?ask=season&season=winter&ref=1961-1990')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      expect(chip(wrapper, 'season').text()).toBe('Was last winter colder than usual here?')
      expect(wrapper.find('#answer-heading').text()).toBe('Was last winter colder than usual here?')
      // the mock winter is warmer than the normal: the answer to "colder" is no
      expect(verdict(wrapper).text()).toMatch(/^No, [\d.]+ °C warmer than usual\.$/)
      const answer = wrapper.find('[data-testid="answer"]').text()
      expect(answer).toMatch(/Winter \d{4}\/\d{2} \(December to February\) averaged/)
      expect(answer).toContain('the winters from 1960/61 to 1989/90 averaged')
      expect(answer).toContain('Each winter against the average of 1960/61 to 1989/90')
      expect((selectOf(wrapper, 'season').element as HTMLSelectElement).value).toBe('winter')
      expect((selectOf(wrapper, 'ref').element as HTMLSelectElement).value).toBe('1961-1990')

      await wrapper.find('[data-testid="explanation-button"]').trigger('click')
      await vi.waitFor(() => expect(wrapper.find('[data-testid="explanation-numbers"]').exists()).toBe(true))
      const numbers = wrapper.find('[data-testid="explanation-numbers"]').text()
      expect(numbers).toMatch(/In winter \d{4}\/\d{2} \(December to February\) the mean was/)
      expect(numbers).toContain('Compared with the winters of 1960/61 to 1989/90: the mean of 30 winters')
    })

    it('change the answer and the link when a choice is made, and ask the backend for nothing more: the whole record serves every season', async () => {
      const wrapper = await mountAsk('/?ask=season')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      const before = asked('values').length
      await selectOf(wrapper, 'season').setValue('winter')
      await vi.waitFor(() => expect(chip(wrapper, 'season').text()).toBe('Was last winter colder than usual here?'))
      expect(useRoute().query).toMatchObject({ ask: 'season', season: 'winter' })
      await selectOf(wrapper, 'ref').setValue('1961-1990')
      await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').text()).toContain('the winters from 1960/61 to 1989/90'))
      expect(useRoute().query).toMatchObject({ ask: 'season', season: 'winter', ref: '1961-1990' })
      expect(asked('values')).toHaveLength(before)
      // the live region says the new verdict
      expect(wrapper.find('[data-testid="answer-status"]').text()).toBe(verdict(wrapper).text())
    })

    it('keep the old link `?ask=summer` meaning the summer against the newest normal, and write the new name once a choice is made', async () => {
      const wrapper = await mountAsk('/?ask=summer')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      expect(chip(wrapper, 'season').attributes('aria-pressed')).toBe('true')
      expect(chip(wrapper, 'season').text()).toBe('Was last summer hotter than usual here?')
      expect(wrapper.find('[data-testid="answer"]').text()).toContain('the summers from 1991 to 2020 averaged')
      await selectOf(wrapper, 'season').setValue('spring')
      await vi.waitFor(() => expect(useRoute().query.ask).toBe('season'))
      expect(chip(wrapper, 'season').text()).toBe('Was last spring warmer than usual here?')
    })

    it('fall back to the defaults for values that are none', async () => {
      const wrapper = await mountAsk('/?ask=season&season=monsoon&ref=1950-1979')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      expect((selectOf(wrapper, 'season').element as HTMLSelectElement).value).toBe('summer')
      expect((selectOf(wrapper, 'ref').element as HTMLSelectElement).value).toBe('1991-2020')
    })

    it('grey out a normal the station has too few seasons of, with how many it has in the option, and say why on the line under the choices', async () => {
      // Arkona's record starts in 1975: 16 of the 30 years of 1961 to 1990
      usePlace().place.value = { id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43, region: 'Mecklenburg-Vorpommern' }
      const wrapper = await mountAsk('/?ask=season&season=winter')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      const options = optionsOf(wrapper, 'ref')
      expect(options.map(option => option.disabled)).toEqual([true, false, false, false])
      expect(options[0]!.text).toBe('1961–1990 = 1960/61–1989/90 (only 16 of 30 seasons here, 20 needed)')
      const note = wrapper.find('[data-testid="choice-note"]')
      expect(note.attributes('role')).toBe('status')
      expect(note.text()).toBe('Greyed out: too few seasons at this station. A normal needs 20 of its 30 seasons.')
    })

    it('answer a link that names a greyed-out normal with the normal the question opens on, and say that the named one has too little data', async () => {
      usePlace().place.value = { id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43, region: 'Mecklenburg-Vorpommern' }
      const wrapper = await mountAsk('/?ask=season&season=winter&ref=1961-1990')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      expect((selectOf(wrapper, 'ref').element as HTMLSelectElement).value).toBe('1991-2020')
      const note = wrapper.find('[data-testid="choice-note"]').text()
      expect(note).toContain('1961–1990 = 1960/61–1989/90 has too little data here for this season: 16 of its 30 seasons, 20 needed. Showing instead: 1991–2020 = 1990/91–2019/20.')
      expect(note).toContain('Greyed out')
      expect(wrapper.find('[data-testid="answer"]').text()).toContain('the winters from 1990/91 to 2019/20 averaged')
      // the other normals answer
      await selectOf(wrapper, 'ref').setValue('1971-2000')
      await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').text()).toContain('the winters from 1970/71 to 1999/00 averaged'))
      expect(wrapper.find('[data-testid="choice-note"]').text()).not.toContain('too little data')
    })

    it('grey out a season the station has too little of, and a link that names it gets the season the question opens on, with a line that says so', async () => {
      // a young record: the winters since 2022 only
      onlyYoungWinter = true
      const wrapper = await mountAsk('/?ask=season&season=winter')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      const winter = optionsOf(wrapper, 'season').find(option => option.value === 'winter')!
      expect(winter.disabled).toBe(true)
      expect(winter.text).toMatch(/^Winter \(only \d+ complete seasons here\)$/)
      expect((selectOf(wrapper, 'season').element as HTMLSelectElement).value).not.toBe('winter')
      expect(wrapper.find('[data-testid="choice-note"]').text()).toContain('Winter has too little data here to compare. Showing instead:')
    })

    it('say nothing under the choices where nothing is greyed out', async () => {
      const wrapper = await mountAsk('/?ask=season&season=summer')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      expect(wrapper.find('[data-testid="choice-note"]').text()).toBe('')
    })

    it('are in German, with the season as a parameter of one sentence', async () => {
      await useNuxtApp().$i18n.setLocale('de')
      const wrapper = await mountAsk('/?ask=season&season=winter')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      expect(chip(wrapper, 'season').text()).toBe('War der letzte Winter hier kälter als sonst?')
      expect(wrapper.find('label[for="answer-season"]').text()).toBe('Jahreszeit')
      await useNuxtApp().$i18n.setLocale('en')
    })
  })

  it('close when the one open is pressed again, and the link follows', async () => {
    const wrapper = await mountAsk()
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(chip(wrapper, 'season').attributes('aria-pressed')).toBe('true'))
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    expect(useRoute().query.ask).toBe('season')
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false))
    expect(chip(wrapper, 'season').attributes('aria-pressed')).toBe('false')
    expect(useRoute().query.ask).toBeUndefined()
    expect(wrapper.find('[data-testid="ask-idle"]').exists()).toBe(true)
  })

  it('open from a link that names the question, and the day of the wind one', async () => {
    const wrapper = await mountAsk('/?ask=wind&day=2025-12-26')
    expect(chip(wrapper, 'day').attributes('aria-pressed')).toBe('true')
    expect(chip(wrapper, 'day').text()).toBe('How windy was it on 26 December 2025?')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Stormy.'))
    expect(asked('values')[0]!.query.get('timestamp')).toBe('2025-12-19/2026-01-02')
  })

  // the day question's measures (GH-3764, step 2b): wind, sun, rain, heat and cold, snow, from the one request the wind was
  describe('the day question and its measure', () => {
    const open = async (query: string) => {
      const wrapper = await mountAsk(`/?${query}`)
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      return wrapper
    }
    const measure = (wrapper: Awaited<ReturnType<typeof mountAsk>>) => wrapper.find('#answer-measure')
    const arkona = { id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43, region: 'Mecklenburg-Vorpommern' }

    it('has the measure as a labelled native select beside the day, outside the button of the question', async () => {
      const wrapper = await open('ask=day&day=2025-12-26')
      const select = measure(wrapper)
      expect(select.element.tagName).toBe('SELECT')
      expect(wrapper.find('label[for="answer-measure"]').text()).toBe('Measure')
      expect(wrapper.find('label[for="answer-day"]').text()).toBe('Day')
      expect(select.findAll('option').map(option => [option.attributes('value'), option.text()])).toEqual([
        ['wind', 'Wind'],
        ['sun', 'Sunshine'],
        ['rain', 'Rain'],
        ['temperature', 'Heat and cold'],
        ['snow', 'Snow'],
      ])
      expect((select.element as HTMLSelectElement).value).toBe('wind')
      expect(chip(wrapper, 'day').element.contains(select.element)).toBe(false)
      expect(chip(wrapper, 'day').attributes('aria-pressed')).toBe('true')
    })

    it.each([
      ['sun', 'How sunny was it on 26 December 2025?', 'Dull.', '1.4 h of sunshine, 20%'],
      ['rain', 'How wet was it on 26 December 2025?', 'Wet.', '6.4 mm of precipitation over the day.'],
      ['temperature', 'How hot or cold was it on 26 December 2025?', 'A frost day.', 'Highest 3.4 °C, lowest -1.2 °C.'],
      ['snow', 'Was there snow on 26 December 2025?', 'Snow on the ground.', 'Snow depth 4.0 cm.'],
    ])('says the %s of the day, in the question, the verdict and the lines under it', async (name, question, word, line) => {
      const wrapper = await open(`ask=day&measure=${name}&day=2025-12-26`)
      expect(chip(wrapper, 'day').text()).toBe(question)
      expect(wrapper.find('[data-testid="answer"] h3').text()).toBe(question)
      await vi.waitFor(() => expect(verdict(wrapper).text()).toBe(word))
      expect(wrapper.find('[data-testid="answer"]').text()).toContain(line)
      expect((measure(wrapper).element as HTMLSelectElement).value).toBe(name)
      expect(wrapper.find('figure figcaption').text()).toMatch(/ per day, in /)
      // the link into the Explorer opens the measure's own parameters
      const parameters = { sun: 'sunshine_duration', rain: 'precipitation_amount', temperature: 'temperature_air_max_2m,temperature_air_min_2m', snow: 'snow_depth' }[name]
      expect(wrapper.find('[data-testid="answer-actions"] a').attributes('href')).toContain(`parameters=${parameters}`)
    })

    it('says a calm, sunny, dry, ordinary day with no snow for 20 December', async () => {
      const read = async (name: string) => {
        const wrapper = await open(`ask=day&measure=${name}&day=2025-12-20`)
        await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
        return verdict(wrapper).text()
      }
      expect(await read('wind')).toBe('Calm.')
      expect(await read('sun')).toBe('Sunny.')
      expect(await read('rain')).toBe('Dry.')
      expect(await read('temperature')).toBe('Neither frost nor a summer day.')
      expect(await read('snow')).toBe('No snow on the ground.')
    })

    it('adds the fresh snow where the station reports it, and the classes a day counts as', async () => {
      const snow = await open('ask=day&measure=snow&day=2025-12-26')
      expect(snow.find('[data-testid="answer"]').text()).toContain('2.0 cm of fresh snow.')
      const cold = await open('ask=day&measure=temperature&day=2025-12-26')
      expect(cold.find('[data-testid="answer"]').text()).toContain('Counts as: frost day.')
    })

    it('changes the measure with the select, in the link, the question and the verdict, and asks the backend nothing new', async () => {
      const wrapper = await open('ask=wind&day=2025-12-26')
      await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Stormy.'))
      expect(asked('values')).toHaveLength(1)
      await measure(wrapper).setValue('sun')
      await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Dull.'))
      // the old name of the chip is replaced by the new one
      await vi.waitFor(() => expect(useRoute().query.ask).toBe('day'))
      expect(useRoute().query.measure).toBe('sun')
      expect(useRoute().query.day).toBe('2025-12-26')
      expect(chip(wrapper, 'day').text()).toBe('How sunny was it on 26 December 2025?')
      await vi.waitFor(() => expect(wrapper.find('[data-testid="answer-status"]').text()).toBe('Dull.'))
      await new Promise(resolve => setTimeout(resolve, 30))
      expect(asked('values')).toHaveLength(1)
      // all the parameters of every measure are in that one request, the fresh snow from its own dataset
      const parameters = asked('values')[0]!.query.get('parameters')!.split(',')
      expect(parameters).toEqual(expect.arrayContaining(['daily/climate_summary/wind_gust_max', 'daily/climate_summary/sunshine_duration', 'daily/climate_summary/precipitation_amount', 'daily/climate_summary/temperature_air_max_2m', 'daily/climate_summary/temperature_air_min_2m', 'daily/climate_summary/snow_depth', 'daily/precipitation_more/snow_depth_new']))
    })

    it('asks again for a new day, whatever the measure', async () => {
      const wrapper = await open('ask=day&measure=rain&day=2025-12-26')
      await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Wet.'))
      await wrapper.find('#answer-day').setValue('2025-12-20')
      await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Dry.'))
      expect(asked('values')).toHaveLength(2)
      expect(asked('values')[1]!.query.get('timestamp')).toBe('2025-12-13/2025-12-27')
      expect(useRoute().query.measure).toBe('rain')
    })

    it('opens on the wind where the link names no measure, and on the same date last year where it names no day', async () => {
      const wrapper = await open('ask=day')
      const lastYear = DateTime.now().minus({ years: 1 })
      expect(chip(wrapper, 'day').text()).toBe(`How windy was it on ${lastYear.setLocale('en').toFormat('d MMMM yyyy')}?`)
      expect((wrapper.find('#answer-day').element as HTMLInputElement).value).toBe(lastYear.toISODate())
      const window = asked('values')[0]!.query.get('timestamp')!.split('/')
      expect(window[0]).toBe(lastYear.minus({ days: 7 }).toISODate())
    })

    it('greys out a measure the station has no reading of for the day, with the reason in its option and in a line under the choices', async () => {
      usePlace().setPlace(arkona)
      const wrapper = await open('ask=day&day=2025-12-26')
      await vi.waitFor(() => expect(measure(wrapper).findAll('option[disabled]')).toHaveLength(1))
      const disabled = measure(wrapper).find('option[disabled]')
      expect(disabled.attributes('value')).toBe('snow')
      expect(disabled.text()).toMatch(/^Snow \(no reading here for .+\)$/)
      expect(wrapper.find('[data-testid="choice-note"]').text()).toMatch(/^Greyed out, with no reading here for .+: snow\.$/)
      expect(wrapper.find('[data-testid="choice-note"]').attributes('role')).toBe('status')
      // the others can be chosen
      expect(measure(wrapper).findAll('option:not([disabled])')).toHaveLength(4)
    })

    it('shows the wind, and says why, where a link names a measure the station has no reading of', async () => {
      usePlace().setPlace(arkona)
      const wrapper = await open('ask=day&measure=snow&day=2025-12-26')
      await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Stormy.'))
      expect((measure(wrapper).element as HTMLSelectElement).value).toBe('wind')
      expect(wrapper.find('[data-testid="choice-note"]').text()).toMatch(/Snow: no reading here for .+\. Showing instead: wind\./)
      expect(chip(wrapper, 'day').text()).toBe('How windy was it on 26 December 2025?')
    })

    it('says in the explanation the rules of the measure, with the mark of what is wetterdienst\'s own, and links the sources', async () => {
      const wrapper = await open('ask=day&measure=sun&day=2025-12-26')
      await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
      await wrapper.find('[data-testid="explanation-button"]').trigger('click')
      await vi.waitFor(() => expect(wrapper.find('[data-testid="explanation-numbers"]').exists()).toBe(true))
      const rules = wrapper.findAll('[data-testid="explanation-rules"] > li').map(rule => rule.attributes('data-rule'))
      expect(rules).toEqual(['daily-values', 'default-day', 'default-measure', 'measure-reading', 'sun-share', 'day-length', 'sun-bands', 'around-window'])
      expect(wrapper.findAll('[data-testid="explanation-rules"] > li[data-own]').map(rule => rule.attributes('data-rule'))).toEqual(['default-day', 'default-measure', 'measure-reading', 'sun-bands', 'around-window'])
      expect(wrapper.find('[data-testid="explanation-numbers"]').text()).toMatch(/Sunshine: 1\.4 h\. At 54\.38° N the Sun could shine 7\.1 h that day, so the day had 20% of the possible sunshine\./)
      const sources = wrapper.findAll('[data-testid="explanation-rules"] a').map(link => link.attributes('href'))
      expect(sources).toEqual(expect.arrayContaining(['/methods#work-wmo-8-i', '/methods#work-dwd-daily-kl']))
      const region = wrapper.find('[data-testid="explanation-region"]').text()
      // the parameters listed are those of the measure asked about
      expect(region).toMatch(/Parameterssunshine_durationLicence/)
      expect(wrapper.find('[data-testid="explanation-full"]').attributes('href')).toBe('/methods#day')
    })
  })

  it.each(['2025-13-45', '2025-02-30'])('keep the section, and the same date last year, for a link whose day (%s) is no day', async (day) => {
    const wrapper = await mountAsk(`/?ask=wind&day=${day}`)
    expect(wrapper.find('[data-testid="ask"]').exists()).toBe(true)
    expect(chip(wrapper, 'day').text()).toBe(`How windy was it on ${DateTime.now().minus({ years: 1 }).setLocale('en').toFormat('d MMMM yyyy')}?`)
  })

  it('say that the answer could not be worked out, with a way to ask again', async () => {
    failValues = true
    const wrapper = await mountAsk()
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('The answer could not be worked out.'))
    expect(wrapper.text()).toContain('The request could not be processed.')
    expect(wrapper.find('[data-testid="answer-status"]').text()).toBe('')
    failValues = false
    await wrapper.findAll('button').find(button => button.text() === 'Retry')!.trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toContain('warmer than usual'))
  })

  it('hand the focus from the Retry that worked to the heading of the question', async () => {
    failValues = true
    const wrapper = await mountAsk()
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('The answer could not be worked out.'))
    const retry = wrapper.findAll('button').find(button => button.text() === 'Retry')!
    ;(retry.element as HTMLElement).focus()
    failValues = false
    await retry.trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toContain('warmer than usual'))
    expect(document.activeElement).toBe(wrapper.find('#answer-heading').element)
  })

  it('are about the place, which names them and which the answers are asked for', async () => {
    usePlace().setPlace({ id: '00183', name: 'Arkona', latitude: 54.68, longitude: 13.43, region: 'Mecklenburg-Vorpommern' })
    const wrapper = await mountAsk()
    expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Arkona')
    expect(chip(wrapper, 'rain').text()).toBe('Will it rain in Arkona tomorrow?')
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    expect(asked('values')[0]!.query.get('stations')).toBe('00183')
  })
})

// "Here" (GH-3651): the reader's own position, given by "Use my location", takes the station nearest to it as the place
describe('the place from the reader\'s position', () => {
  function mockBrowser(options: { code?: number } = {}) {
    const getCurrentPosition = vi.fn((success: (position: unknown) => void, failure: (error: unknown) => void) => {
      if (options.code)
        failure({ code: options.code })
      else
        success({ coords: { latitude: 53.6012, longitude: 10.0499 } })
    })
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: vi.fn(async () => ({ state: 'prompt' })) } })
    return getCurrentPosition
  }
  // the position's own state only: the place is the file's, which each test sets
  const clearLocation = () => clearNuxtState(['wd-location-position', 'wd-location-failure', 'wd-location-busy', 'wd-location-remember', 'wd-location-not-kept', 'wd-location-not-kept-count', 'wd-location-withdrawn', 'wd-location-checking', 'wd-location-loaded'])
  beforeEach(() => {
    clearLocation()
  })
  afterEach(() => {
    delete (navigator as any).geolocation
    delete (navigator as any).permissions
    vi.unstubAllGlobals()
    clearLocation()
  })
  const locate = (wrapper: Awaited<ReturnType<typeof mountAsk>>) => wrapper.find('[data-testid="use-my-location-button"]')

  it('asks the browser for nothing until the button is pressed', async () => {
    const getCurrentPosition = mockBrowser()
    await mountAsk()
    expect(getCurrentPosition).not.toHaveBeenCalled()
    expect(requests).toEqual([])
  })

  it('makes the nearest DWD station the place that the questions are about, and tells how far it is', async () => {
    mockBrowser()
    const wrapper = await mountAsk()
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Hamburg-Fuhlsbüttel'))

    const request = asked('stations')[0]!.query
    // the rounded position, asked as the stations request of the questions' own network
    expect(Object.fromEntries(request)).toEqual({ provider: 'dwd', network: 'observation', parameters: 'daily/climate_summary', latitude: '53.6', longitude: '10.05', rank: '1' })
    expect(wrapper.find('[data-testid="use-my-location-status"]').text()).toMatch(/^Asking about Hamburg-Fuhlsbüttel, the station \d+(\.\d)? km from your position\.$/)
    expect(chip(wrapper, 'rain').text()).toBe('Will it rain in Hamburg-Fuhlsbüttel tomorrow?')

    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    expect(asked('values')[0]!.query.get('stations')).toBe('01975')
  })

  it('keeps the place for this visit only, unless the reader ticked remember', async () => {
    mockBrowser()
    const wrapper = await mountAsk()
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Hamburg-Fuhlsbüttel'))
    expect(localStorage.getItem('wd-place')).toBeNull()
    expect(localStorage.getItem('wd-location')).toBeNull()
  })

  it('keeps the place in the browser with the position when remember is ticked', async () => {
    mockBrowser()
    const wrapper = await mountAsk()
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(wrapper.find('button[role="checkbox"]').exists()).toBe(true))
    await wrapper.find('button[role="checkbox"]').trigger('click')
    await vi.waitFor(() => expect(localStorage.getItem('wd-place')).not.toBeNull())
    expect(JSON.parse(localStorage.getItem('wd-place')!).id).toBe('01975')
    expect(JSON.parse(localStorage.getItem('wd-location')!)).toEqual({ latitude: 53.6, longitude: 10.05 })
  })

  it('takes the place of the link out of the address, and keeps the position out of it', async () => {
    mockBrowser()
    const wrapper = await mountAsk('/?place=02564&ask=rain')
    expect(useRoute().fullPath, 'the link names a place').toContain('place=02564')
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Hamburg-Fuhlsbüttel'))
    // the place is set, and the address follows: the component takes the place out with `router.replace`, a navigation
    // that settles after the page shows the new place, so the address is read once it has (it was read at once, and
    // failed when the navigation was still on its way)
    await vi.waitFor(() => expect(useRoute().fullPath).not.toContain('place='))
    const address = useRoute().fullPath
    expect(address).not.toContain('place=')
    expect(address).toContain('ask=rain')
    expect(address).not.toMatch(/lat|lon|53\.6|10\.05/)
  })

  it('takes the place back, in the browser and in the page, when the reader forgets the position', async () => {
    mockBrowser()
    const wrapper = await mountAsk()
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(wrapper.find('button[role="checkbox"]').exists()).toBe(true))
    await wrapper.find('button[role="checkbox"]').trigger('click')
    await vi.waitFor(() => expect(localStorage.getItem('wd-place')).not.toBeNull())

    // "Stored" opens the position and the way to forget it; the popover is teleported to the body
    await wrapper.find('[data-testid="use-my-location-stored"]').trigger('click')
    await vi.waitFor(() => expect(document.body.querySelector('[data-testid="use-my-location-forget"]')).not.toBeNull())
    document.body.querySelector<HTMLElement>('[data-testid="use-my-location-forget"]')!.click()
    await vi.waitFor(() => expect(localStorage.getItem('wd-place')).toBeNull())
    expect(localStorage.getItem('wd-location')).toBeNull()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Kiel-Holtenau'))
  })

  it('drops a lookup that is still on its way when the reader forgets the position (GH-4014): the place and the status stay as they are', async () => {
    mockBrowser()
    let release!: () => void
    holdNearest = new Promise((resolve) => {
      release = resolve
    })
    onTestFinished(() => {
      holdNearest = null
    })
    const wrapper = await mountAsk()
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(1))
    // the position is in hand, so the box is there: ticked and forgotten while the nearest station is looked up
    await vi.waitFor(() => expect(wrapper.find('button[role="checkbox"]').exists()).toBe(true))
    await wrapper.find('button[role="checkbox"]').trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="use-my-location-stored"]').exists()).toBe(true))
    await wrapper.find('[data-testid="use-my-location-stored"]').trigger('click')
    await vi.waitFor(() => expect(document.body.querySelector('[data-testid="use-my-location-forget"]')).not.toBeNull())
    document.body.querySelector<HTMLElement>('[data-testid="use-my-location-forget"]')!.click()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="use-my-location-stored"]').exists()).toBe(false))
    expect(locate(wrapper).attributes('aria-busy')).toBe('false')

    release()
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Kiel-Holtenau')
    expect(wrapper.find('[data-testid="use-my-location-status"]').text()).toBe('')
    expect(localStorage.getItem('wd-place')).toBeNull()
    expect(localStorage.getItem('wd-location')).toBeNull()
  })

  // GH-4014: the station that a stored position made is the place of the home page as it loads, so the permission is looked
  // at before the questions are asked about it
  describe('with a stored position and the station it made, at load', () => {
    const STORED_STATION = { id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.63, longitude: 10, region: 'Hamburg', fromPosition: true }
    function storePosition(state: PermissionState, hold?: { answer?: (state: PermissionState) => void }) {
      localStorage.setItem('wd-location', JSON.stringify({ latitude: 53.6, longitude: 10.05 }))
      localStorage.setItem('wd-place', JSON.stringify(STORED_STATION))
      usePlace().place.value = STORED_STATION
      const getCurrentPosition = mockBrowser()
      const query = vi.fn(() => new Promise((resolve) => {
        if (hold)
          hold.answer = answered => resolve({ state: answered })
        else
          resolve({ state })
      }))
      Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query } })
      return { getCurrentPosition, query }
    }
    afterEach(() => localStorage.clear())
    /** What was asked about the stored station: a request that carries its position or its id */
    const aboutStored = () => requests.filter(request => request.query.get('latitude') === '53.63' || request.query.get('stations') === '01975')

    it('asks nothing about that station while the permission is looked at, and nothing after it where it is `denied`: the place is Kiel, and the reader is told', async () => {
      const hold: { answer?: (state: PermissionState) => void } = {}
      storePosition('denied', hold)
      const wrapper = await mountAsk('/?ask=rain')
      await vi.waitFor(() => expect(hold.answer).toBeDefined())
      await Promise.resolve()
      expect(wrapper.find('[data-testid="answer"]').exists()).toBe(false)
      expect(requests.filter(request => request.path !== 'providers')).toEqual([])

      hold.answer!('denied')
      await vi.waitFor(() => expect(wrapper.find('[data-testid="use-my-location-withdrawn"]').text()).toBe('Your browser no longer allows location for this site, so the stored position was deleted.'))
      expect(usePlace().place.value.id).toBe(DEFAULT_PLACE.id)
      expect(localStorage.getItem('wd-location')).toBeNull()
      expect(localStorage.getItem('wd-place')).toBeNull()
      // the question is asked about Kiel instead
      await vi.waitFor(() => expect(requests.some(request => request.query.get('latitude') === String(DEFAULT_PLACE.latitude))).toBe(true))
      expect(aboutStored()).toEqual([])
    })

    it('asks about that station once the permission is found `granted`', async () => {
      const hold: { answer?: (state: PermissionState) => void } = {}
      storePosition('granted', hold)
      const wrapper = await mountAsk('/?ask=rain')
      await vi.waitFor(() => expect(hold.answer).toBeDefined())
      await Promise.resolve()
      expect(aboutStored()).toEqual([])

      hold.answer!('granted')
      await vi.waitFor(() => expect(aboutStored().length).toBeGreaterThan(0))
      expect(usePlace().place.value.id).toBe('01975')
      expect(wrapper.find('[data-testid="use-my-location-withdrawn"]').text()).toBe('')
    })
  })

  it('leaves the place as it was where the reader refuses, and says so in the alert region', async () => {
    const getCurrentPosition = mockBrowser({ code: 1 })
    const wrapper = await mountAsk()
    await locate(wrapper).trigger('click')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="use-my-location-problem"]').text()).toContain('Your browser blocks location for this site'))
    expect(getCurrentPosition).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Kiel-Holtenau')
    expect(asked('stations')).toEqual([])
    // the questions still work
    await chip(wrapper, 'season').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
  })
})

// The answers follow the unit settings (GH-3980): the request carries the unit, the sentences, the chart and its table say the unit
// the answer reports, the verdict is the same in every unit, and a change of the unit refetches
describe('the answers in the unit of the settings', () => {
  const settings = () => useSettings().settings.value

  it('says the summer in degrees Fahrenheit, with the difference as degrees of it, and the same verdict', async () => {
    const celsius = await mountAsk('/?ask=summer')
    await vi.waitFor(() => expect(verdict(celsius).text()).toMatch(/^Yes, [\d.]+ °C warmer than usual\.$/))
    const inCelsius = Number(/([\d.]+) °C/.exec(verdict(celsius).text())![1])
    celsius.unmount()
    mounted.pop()

    settings().units.temperature = 'degree_fahrenheit'
    const wrapper = await mountAsk('/?ask=summer')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toMatch(/^Yes, [\d.]+ °F warmer than usual\.$/))
    expect(JSON.parse(asked('values').at(-1)!.query.get('unit_targets')!)).toEqual({ temperature: 'degree_fahrenheit' })
    // 1 degree Celsius is 1.8 degrees Fahrenheit
    expect(Number(/([\d.]+) °F/.exec(verdict(wrapper).text())![1])).toBeCloseTo(inCelsius * 1.8, 0)
    expect(wrapper.text()).toContain('averaged')
    expect(wrapper.text()).toMatch(/averaged [\d.]+ °F;/)
    expect(wrapper.find('figure figcaption').text()).toContain('in °F')
    expect(wrapper.find('figure table thead th:last-child').text()).toBe('°F')
    expect(wrapper.text()).not.toContain('°C')
  })

  it.each([
    ['kilometer_per_hour', 'km/h', 77.8],
    ['knots', 'kn', 42],
    ['beaufort', 'bft', 8.7],
  ])('says the wind in %s, with the same verdict and the same Beaufort force', async (unit, symbol, gust) => {
    settings().units.speed = unit
    const wrapper = await mountAsk('/?ask=wind&day=2025-12-26')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Stormy.'))
    expect(JSON.parse(asked('values')[0]!.query.get('unit_targets')!)).toEqual({ ...DAY_TARGETS, speed: unit })
    expect(wrapper.text()).toContain(`Strongest gust ${gust}`)
    expect(wrapper.text()).toMatch(new RegExp(`Strongest gust [\\d.]+ ${symbol.replace('/', '\\/')}, Beaufort 9\\.`))
    expect(wrapper.text()).toMatch(new RegExp(`Mean wind [\\d.]+ ${symbol.replace('/', '\\/')}, Beaufort 5\\.`))
    expect(wrapper.find('figure figcaption').text()).toBe(`Strongest gust per day, in ${symbol}`)
  })

  it('says the rain in litres per square metre, and asks the chance as a decimal whatever the settings', async () => {
    settings().units.precipitation = 'liter_per_square_meter'
    settings().units.fraction = 'one_eighth'
    const wrapper = await mountAsk('/?ask=rain')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Yes, rain is likely.'))
    expect(JSON.parse(asked('values')[0]!.query.get('unit_targets')!)).toEqual({ precipitation: 'liter_per_square_meter', fraction: 'decimal' })
    expect(wrapper.text()).toMatch(/[\d.]+ l\/m² forecast for the whole day\./)
    expect(wrapper.text()).toMatch(/Wettest hour: 15:00 to 16:00, [\d.]+ l\/m²\./)
    expect(wrapper.find('figure figcaption').text()).toBe('Rain per hour tomorrow, in l/m²')
    expect(wrapper.text()).toContain('Highest chance of rain in any hour: 85%.')
  })

  it('asks for the values as the source has them, and reads the unit the answer says, where the settings do not convert', async () => {
    settings().convertUnits = false
    const wrapper = await mountAsk('/?ask=wind&day=2025-12-26')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Stormy.'))
    expect(asked('values')[0]!.query.get('convert_units')).toBe('false')
    expect(wrapper.text()).toMatch(/Strongest gust 21\.6 m\/s, Beaufort 9\./)
  })

  it('asks again, in the new unit, where the settings change while the answer is shown', async () => {
    const wrapper = await mountAsk('/?ask=wind&day=2025-12-26')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Stormy.'))
    expect(asked('values')).toHaveLength(1)
    settings().units.speed = 'kilometer_per_hour'
    await vi.waitFor(() => expect(asked('values')).toHaveLength(2))
    await vi.waitFor(() => expect(wrapper.text()).toContain('km/h'))
    expect(JSON.parse(asked('values')[1]!.query.get('unit_targets')!)).toEqual({ ...DAY_TARGETS, speed: 'kilometer_per_hour' })
    await new Promise(resolve => setTimeout(resolve, 30))
    expect(asked('values')).toHaveLength(2)
  })

  it('leaves the answer as it is where the unit of a quantity it does not read changes', async () => {
    const wrapper = await mountAsk('/?ask=wind&day=2025-12-26')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Stormy.'))
    settings().units.pressure = 'pascal'
    settings().units.fraction = 'one_eighth'
    await new Promise(resolve => setTimeout(resolve, 30))
    expect(asked('values')).toHaveLength(1)
  })

  it('asks again where the unit of any quantity the day question reads changes, the temperature of the wind answer included: one request serves every measure', async () => {
    const wrapper = await mountAsk('/?ask=day&measure=temperature&day=2025-12-26')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('A frost day.'))
    expect(wrapper.text()).toContain('Highest 3.4 °C, lowest -1.2 °C.')
    settings().units.temperature = 'degree_fahrenheit'
    await vi.waitFor(() => expect(asked('values')).toHaveLength(2))
    await vi.waitFor(() => expect(wrapper.text()).toContain('Highest 38.1 °F, lowest 29.8 °F.'))
    // 29.8 °F is below 32 °F: the verdict is the same in every unit
    expect(verdict(wrapper).text()).toBe('A frost day.')
    expect(JSON.parse(asked('values')[1]!.query.get('unit_targets')!)).toEqual({ ...DAY_TARGETS, temperature: 'degree_fahrenheit' })
  })

  it('shows the answer of the newest request where the unit changes while one is under way, followed by one more fetch', async () => {
    let release!: () => void
    holdValues = new Promise<void>((resolve) => {
      release = resolve
    })
    const wrapper = await mountAsk('/?ask=wind&day=2025-12-26')
    await vi.waitFor(() => expect(asked('values')).toHaveLength(1))
    settings().units.speed = 'knots'
    await vi.waitFor(() => expect(asked('values')).toHaveLength(2))
    release()
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Stormy.'))
    expect(wrapper.text()).toMatch(/Strongest gust [\d.]+ kn,/)
    expect(wrapper.text()).not.toContain('m/s')
    expect(asked('values')).toHaveLength(2)
  })

  it('keeps the answer of the newer request where the older one comes back last, as the first visit\'s seeding of the settings makes it', async () => {
    // the request in metres per second is held; the unit changes to knots, and that answer comes first
    let release!: () => void
    holdValues = new Promise<void>((resolve) => {
      release = resolve
    })
    holdOnlySpeed = 'meter_per_second'
    const wrapper = await mountAsk('/?ask=wind&day=2025-12-26')
    await vi.waitFor(() => expect(asked('values')).toHaveLength(1))
    settings().units.speed = 'knots'
    await vi.waitFor(() => expect(asked('values')).toHaveLength(2))
    await vi.waitFor(() => expect(wrapper.text()).toMatch(/Strongest gust [\d.]+ kn,/))
    // now the older one returns
    release()
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(wrapper.text()).toMatch(/Strongest gust [\d.]+ kn,/)
    expect(wrapper.text()).not.toContain('m/s')
    expect(wrapper.find('figure figcaption').text()).toBe('Strongest gust per day, in kn')
  })

  it('asks again for no unit where the values are not converted: the unit chosen changes nothing of them', async () => {
    settings().convertUnits = false
    const wrapper = await mountAsk('/?ask=wind&day=2025-12-26')
    await vi.waitFor(() => expect(verdict(wrapper).text()).toBe('Stormy.'))
    settings().units.speed = 'knots'
    await new Promise(resolve => setTimeout(resolve, 30))
    expect(asked('values')).toHaveLength(1)
  })
})

describe('a shared answer link (GH-4870)', () => {
  const headingFocused = () => document.activeElement?.id === 'answer-heading'
  let scrolled: ReturnType<typeof vi.spyOn>
  beforeEach(() => {
    scrolled = vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(() => {})
  })
  afterEach(() => scrolled.mockRestore())
  const scrolledToStart = () => scrolled.mock.calls.filter((call: unknown[]) => (call[0] as ScrollIntoViewOptions | undefined)?.block === 'start')

  it('goes to the answer once it is drawn, with the focus on its heading', async () => {
    let release!: () => void
    holdValues = new Promise((resolve) => {
      release = resolve
    })
    const wrapper = await mountAsk('/?ask=rain')
    await flushPromises()
    expect(headingFocused()).toBe(false)
    expect(scrolledToStart()).toEqual([])
    release()
    await vi.waitFor(() => expect(headingFocused()).toBe(true))
    expect(verdict(wrapper).exists()).toBe(true)
    expect(scrolledToStart()).toHaveLength(1)
  })

  it('stays where the reader has pressed a key in the meantime', async () => {
    let release!: () => void
    holdValues = new Promise((resolve) => {
      release = resolve
    })
    const wrapper = await mountAsk('/?ask=rain')
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab' }))
    release()
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    await flushPromises()
    expect(headingFocused()).toBe(false)
    expect(scrolledToStart()).toEqual([])
  })

  it('stays at the top where the station of the link is not there, which is said there', async () => {
    const wrapper = await mountAsk('/?ask=rain&place=99999')
    await vi.waitFor(() => expect(wrapper.text()).toContain('The place in the link was not found.'))
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    await flushPromises()
    expect(headingFocused()).toBe(false)
    expect(scrolledToStart()).toEqual([])
  })

  it('does not go to a question that is pressed on a page opened without one', async () => {
    const wrapper = await mountAsk()
    await chip(wrapper, 'rain').trigger('click')
    await vi.waitFor(() => expect(verdict(wrapper).exists()).toBe(true))
    await flushPromises()
    expect(headingFocused()).toBe(false)
    expect(scrolledToStart()).toEqual([])
  })
})

describe('an answer whose reading never comes (GH-5079)', () => {
  it('is given up, told with a Retry and without the browser\'s words for it', async () => {
    holdValues = new Promise(() => {})
    const wrapper = await mountAsk()
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['Date', 'setTimeout', 'clearTimeout'] })
    vi.setSystemTime(new Date(TODAY))
    await chip(wrapper, 'rain').trigger('click')
    await vi.waitFor(() => expect(asked('values')).toHaveLength(1))
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    const panel = () => wrapper.find('[data-testid="answer"]').text()
    await vi.waitFor(() => expect(panel()).toContain('Retry'))
    expect(panel()).not.toContain('No answer came')
  })
})

describe('a lookup of a station that neither answers nor fails (GH-5163)', () => {
  function neverAnswered() {
    holdStations = new Promise(() => {})
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['Date', 'setTimeout', 'clearTimeout'] })
    vi.setSystemTime(new Date(TODAY))
  }
  async function givenUp(wrapper: Awaited<ReturnType<typeof mountAsk>>) {
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(1))
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-outage-text"]').exists()).toBe(true))
    expect(wrapper.text()).not.toContain('No answer came')
    expect(wrapper.find('[data-testid="place-outage-retry"]').exists()).toBe(true)
  }

  it('is given up for the station of a link', async () => {
    neverAnswered()
    const wrapper = await mountAsk('/?place=04466&ask=rain')
    await givenUp(wrapper)
  })

  it('is given up for the town of a link', async () => {
    neverAnswered()
    const wrapper = await mountAsk('/?lat=47.7610&lon=11.5596&placeName=Bad%20T%C3%B6lz&ask=rain')
    await givenUp(wrapper)
  })

  it('is given up for the station near the reader\'s position', async () => {
    const getCurrentPosition = vi.fn((success: (position: unknown) => void) => success({ coords: { latitude: 53.6012, longitude: 10.0499 } }))
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    neverAnswered()
    const wrapper = await mountAsk()
    await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
    await givenUp(wrapper)
    expect(wrapper.find('[data-testid="use-my-location-button"]').attributes('aria-busy')).toBe('false')
  })
})

describe('a place chosen while the browser is still asked for the position (GH-5166)', () => {
  it.each([
    ['a station', async (wrapper: any) => {
      await wrapper.find('[data-testid="place-button"]').trigger('click')
      const palette = () => wrapper.findComponent(AppCommandPalette)
      await vi.waitFor(() => expect(palette().exists()).toBe(true))
      palette().vm.$emit('place', { id: '04466' })
      await vi.waitFor(() => expect(palette().exists()).toBe(false))
    }],
    ['a saved place', (wrapper: any) => chooseSaved(wrapper, { kind: 'station', id: 's', name: 'Schleswig', region: null, latitude: 54.5, longitude: 9.5, station: { provider: 'dwd', network: 'observation', id: '04466' } })],
  ])('keeps %s where the position arrives after it', async (_name, choose) => {
    let fix: (() => void) | undefined
    const getCurrentPosition = vi.fn((success: (position: unknown) => void) => {
      fix = () => success({ coords: { latitude: 53.6012, longitude: 10.0499 } })
    })
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    const wrapper = await mountAsk()
    await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
    await vi.waitFor(() => expect(fix).toBeDefined())
    await choose(wrapper)
    await flushPromises()
    fix!()
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(asked('stations').filter(request => request.query.get('rank') === '1')).toEqual([])
    expect(wrapper.find('[data-testid="place-button"]').text()).not.toContain('Hamburg-Fuhlsbüttel')
  })
})

describe('a lookup of the position that a chosen place drops (GH-5166)', () => {
  it('takes the button out of "Locating" at once', async () => {
    const getCurrentPosition = vi.fn((success: (position: unknown) => void) => success({ coords: { latitude: 53.6012, longitude: 10.0499 } }))
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    holdNearest = new Promise(() => {})
    onTestFinished(() => {
      holdNearest = null
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    const wrapper = await mountAsk()
    const button = () => wrapper.find('[data-testid="use-my-location-button"]')
    await button().trigger('click')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(1))
    expect(button().attributes('aria-busy')).toBe('true')
    await chooseSaved(wrapper, { kind: 'station', id: 's', name: 'Schleswig', region: null, latitude: 54.5, longitude: 9.5, station: { provider: 'dwd', network: 'observation', id: '04466' } })
    await flushPromises()
    expect(button().attributes('aria-busy')).toBe('false')
  })
})

describe('a Retry pressed while the browser is still asked for the position (GH-5166)', () => {
  it('is the later choice: the position asked for before it is not used', async () => {
    let fix: (() => void) | undefined
    const getCurrentPosition = vi.fn((success: (position: unknown) => void) => {
      fix = () => success({ coords: { latitude: 53.6012, longitude: 10.0499 } })
    })
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    holdStations = new Promise(() => {})
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['Date', 'setTimeout', 'clearTimeout'] })
    vi.setSystemTime(new Date(TODAY))
    const wrapper = await mountAsk('/?place=04466&ask=rain')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(1))
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="place-outage-retry"]').exists()).toBe(true))
    holdStations = null
    await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
    await vi.waitFor(() => expect(fix).toBeDefined())
    await wrapper.find('[data-testid="place-outage-retry"]').trigger('click')
    await vi.waitFor(() => expect(asked('stations')).toHaveLength(2))
    fix!()
    await vi.advanceTimersByTimeAsync(100)
    // the station near the position is the observation network's: the rain answer asks for a forecast point by rank too
    expect(asked('stations').filter(request => request.query.get('rank') === '1' && request.query.get('network') === 'observation')).toEqual([])
  })
})

describe('another place of the address while the browser is still asked for the position (GH-5202)', () => {
  it.each([
    ['a station', '/?place=01975'],
    ['a town', '/?lat=54.5&lon=9.5&placeName=Schleswig'],
  ])('is the later choice for %s: the position is not used', async (_name, address) => {
    let fix: (() => void) | undefined
    const getCurrentPosition = vi.fn((success: (position: unknown) => void) => {
      fix = () => success({ coords: { latitude: 53.6012, longitude: 10.0499 } })
    })
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    const wrapper = await mountAsk('/?place=04466')
    await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
    await vi.waitFor(() => expect(fix).toBeDefined())
    await useRouter().push(address)
    await flushPromises()
    fix!()
    await new Promise(resolve => setTimeout(resolve, 100))
    // a town is looked up by rank too, with more candidates than one
    expect(asked('stations').filter(request => request.query.get('rank') === '1')).toEqual([])
    expect(useRouter().currentRoute.value.fullPath).toContain(address.slice(2, 8))
  })
})

describe('back to the place still shown while the browser is still asked for the position (GH-5202)', () => {
  it.each([
    ['a station', `/?place=${DEFAULT_PLACE.id}`, '/?place=04466'],
    ['a town', '/?lat=54.5&lon=9.5&placeName=Schleswig', '/?place=04466'],
  ])('is the later choice for %s', async (name, shown, other) => {
    let fix: (() => void) | undefined
    const getCurrentPosition = vi.fn((success: (position: unknown) => void) => {
      fix = () => success({ coords: { latitude: 53.6012, longitude: 10.0499 } })
    })
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      holdStations = null
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    const wrapper = await mountAsk(shown)
    if (name === 'a town')
      await vi.waitFor(() => expect(wrapper.find('[data-testid="place-button"]').text()).toContain('Schleswig'))
    // the other place is still looked up, so the one shown stays
    holdStations = new Promise(() => {})
    await useRouter().push(other)
    await flushPromises()
    await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
    await vi.waitFor(() => expect(fix).toBeDefined())
    await useRouter().push(shown)
    await flushPromises()
    requests.length = 0
    holdStations = null
    fix!()
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(asked('stations').filter(request => request.query.get('rank') === '1')).toEqual([])
  })
})

describe('a town with no region chosen over a link\'s town that has one (GH-5202)', () => {
  it('writes its own address, which is no later choice than a position asked for meanwhile', async () => {
    let fix: (() => void) | undefined
    const getCurrentPosition = vi.fn((success: (position: unknown) => void) => {
      fix = () => success({ coords: { latitude: 53.6012, longitude: 10.0499 } })
    })
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      holdStations = null
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    const wrapper = await mountAsk('/?lat=54.5&lon=9.5&placeName=Schleswig&placeRegion=Bayern')
    await flushPromises()
    let release!: () => void
    holdStations = new Promise<void>((resolve) => {
      release = resolve
    })
    await chooseSaved(wrapper, { kind: 'town', id: 't', name: 'Monaco', region: null, latitude: 53.6, longitude: 10 })
    await wrapper.find('[data-testid="use-my-location-button"]').trigger('click')
    await vi.waitFor(() => expect(fix).toBeDefined())
    holdStations = null
    release()
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query.placeName).toBe('Monaco'))
    expect(useRouter().currentRoute.value.query.placeRegion).toBeUndefined()
    fix!()
    await vi.waitFor(() => expect(asked('stations').filter(request => request.query.get('rank') === '1')).toHaveLength(1))
  })
})
