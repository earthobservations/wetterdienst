import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { getQuery, setResponseStatus } from 'h3'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { nextTick } from 'vue'
import { clearNuxtData, clearNuxtState, useRouter } from '#imports'
import CompareSide from '~/components/CompareSide.vue'
import StationPicker from '~/components/StationPicker.vue'
import ComparePage from '~/pages/compare.vue'
import { COMPARE_MEASURES } from '~/utils/compare-measures'
import { overlapOf, rollUpAll } from '~/utils/compare-rollup'
import { recordsOfAnswer } from '~/utils/compare-source'
import { distanceKm, formatDistance } from '~/utils/map-tool'
import { CATALOGUE_TIMEOUT_MS } from '~/utils/within-deadline'
import { compareStationsAnswer, ghcnColumnsAnswer, ghcnStatisticsAnswer, interpolateAnswer, statisticsAnswer } from '../../helpers/compare-answer'
import { providersAnswer } from '../fixtures/providers'

// The comparison of two stations (GH-4826), through the page: the link, the request, the table, the honesty block, the states of a short record, a station that
// did not arrive, a failure, and what the page writes back to the address.

const asked: Array<Record<string, string>> = []
let respond: (query: Record<string, string>) => unknown = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp! })
let status = 200
let failWith = 0
let stationsStatus = 200
let stationsOutage = false
/** Stations the list of DWD has besides the usual ones */
let moreStations: Array<Record<string, unknown>> = []
/** The list of stations is held until the test lets it go, where a test needs the order of two answers */
let gate: Promise<void> | null = null
registerEndpoint('/api/statistics', (event) => {
  const query = getQuery(event) as Record<string, string>
  asked.push(query)
  if (failWith && asked.length > 1)
    status = failWith
  if (status !== 200)
    setResponseStatus(event, status)
  return status === 200 ? respond(query) : { detail: 'The backend is down' }
})
registerEndpoint('/api/stations', async (event) => {
  await gate
  if (stationsStatus !== 200)
    setResponseStatus(event, stationsStatus)
  if (stationsStatus !== 200)
    return { detail: 'no list' }
  const list = compareStationsAnswer()
  const answer = { ...list, stations: [...list.stations, ...moreStations] }
  return stationsOutage ? { ...answer, metadata: { warnings: [{ code: 'file-skipped', message: 'DWD did not deliver a directory.' }] } } : answer
})
registerEndpoint('/api/providers', () => providersAnswer())
/** What the estimates of a test are asked with, and what they answer */
const estimated: Array<Record<string, string>> = []
let estimate: Parameters<typeof interpolateAnswer>[1] = {}
registerEndpoint('/api/interpolate', (event) => {
  const query = getQuery(event) as Record<string, string>
  estimated.push(query)
  return interpolateAnswer(query, estimate)
})
let ghcnStations: Parameters<typeof ghcnColumnsAnswer>[0]
registerEndpoint('/_ghcn/map-stations', () => ghcnColumnsAnswer(ghcnStations))

const mounted: Array<{ unmount: () => void }> = []
async function mountCompare(query = '') {
  const wrapper = await mountSuspended(ComparePage, { route: `/compare${query}`, attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}
type Wrapper = Awaited<ReturnType<typeof mountCompare>>
const byId = (wrapper: Wrapper, id: string) => wrapper.find(`[data-testid="${id}"]`)
const queryOfRoute = () => useRouter().currentRoute.value.query
const shown = (wrapper: Wrapper) => vi.waitFor(() => expect(byId(wrapper, 'compare-table').exists()).toBe(true), { timeout: 5000 })

const BAD_TOELZ = { id: 'bad-toelz', name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596, kind: 'town' }
const MUNICH_HAMBURG = '?side=dwd/observation/03379&side=dwd/observation/01975'

afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  asked.length = 0
  estimated.length = 0
  estimate = {}
  respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp! })
  status = 200
  failWith = 0
  stationsStatus = 200
  stationsOutage = false
  gate = null
  ghcnStations = undefined
  moreStations = []
  clearNuxtData()
})

describe('the page with no side', () => {
  it('is a page of its own with the method under it, and asks for no statistics', async () => {
    const wrapper = await mountCompare()
    expect(wrapper.find('h1').text()).toBe('Compare')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-empty').exists()).toBe(true))
    expect(byId(wrapper, 'compare-empty').text()).toContain('Choose a station or a place for side A and for side B')
    expect(wrapper.find('#compare-method-title').text()).toBe('How the figures are made')
    expect(asked).toEqual([])
  })

  it('asks for the second side where one is chosen', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/03379')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-empty').text()).toContain('Choose side B too.'))
    expect(asked).toEqual([])
  })

  it('says that both sides are the same station, and asks for nothing', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/03379&side=dwd/observation/03379')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-same').exists()).toBe(true))
    expect(byId(wrapper, 'compare-same').text()).toBe('Both sides are the same station. Choose another station or place for one of them.')
    expect(asked).toEqual([])
    // and the link is read back as it was written
    expect(queryOfRoute().side).toEqual(['dwd/observation/03379', 'dwd/observation/03379'])
  })

  it('does not tell a reader who chose both sides to choose them, but why there is no comparison: the list of stations that failed', async () => {
    stationsStatus = 500
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-empty').text()).toContain('The stations with monthly values could not be loaded.'))
    expect(byId(wrapper, 'compare-empty').text()).not.toContain('Choose a station or a place')
  })

  it('tells an outage of the list of stations as one, with Retry, and says of no station that it is not in the list', async () => {
    stationsOutage = true
    const wrapper = await mountCompare('?side=dwd/observation/99999&side=dwd/observation/01975')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-stations-failed').exists()).toBe(true))
    expect(byId(wrapper, 'compare-unknown-a').exists()).toBe(false)
    expect(byId(wrapper, 'compare-empty').text()).toContain('The stations with monthly values could not be loaded.')
    stationsOutage = false
    await byId(wrapper, 'compare-stations-failed').find('button').trigger('click')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-unknown-a').exists()).toBe(true))
    expect(byId(wrapper, 'compare-stations-failed').exists()).toBe(false)
  })

  it('takes no station of a list that may be partial for a place, and gives it its station when the whole list is in', async () => {
    stationsOutage = true
    const wrapper = await mountCompare('?side=dwd/observation/01975')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-stations-failed').exists()).toBe(true))
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').find('[role="status"]').text()).toBe('The stations with monthly values could not be loaded.'))
    expect(queryOfRoute().side).toBe('dwd/observation/01975')
    stationsOutage = false
    await byId(wrapper, 'compare-stations-failed').find('button').trigger('click')
    await shown(wrapper)
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/03379']))
  })

  it('keeps side B where only B is chosen: the letters are the same after a reload', async () => {
    const wrapper = await mountCompare('?side=&side=dwd/observation/03379')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-empty').text()).toContain('Choose side A too.'))
    expect(queryOfRoute().side).toEqual(['', 'dwd/observation/03379'])
  })

  it('shows a link that the search or the back button brings while the page is open', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    await useRouter().push('/compare')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-empty').exists()).toBe(true))
    expect(asked).toHaveLength(1)
    await useRouter().push('/compare?side=dwd/observation/00433&side=dwd/observation/01975&period=1981/2010')
    await shown(wrapper)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-honesty').text()).toContain('A: Berlin-Tempelhof (station 00433)'))
    await vi.waitFor(() => expect(asked.at(-1)!.timestamp).toBe('1981/2010'))
    // the stations and the years of a link come together: one asking, not the new stations over the old years first
    expect(asked.map(query => `${query.stations}|${query.timestamp}`)).toEqual(['01975,03379|1991/2020', '00433,01975|1981/2010'])
  })

  it('says that a station of the link has no monthly values, beside its side', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/99999&side=dwd/observation/01975')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-unknown-a').exists()).toBe(true))
    expect(byId(wrapper, 'compare-unknown-a').text()).toBe('Station 99999 is not among the DWD stations that have both the monthly climate summary and the monthly climate indices (frost and summer days), so it cannot be compared here.')
    expect(asked).toEqual([])
  })
})

describe('the pickers', () => {
  it('head their stations as DWD\'s, not as forecast stations (GH-4850)', async () => {
    const wrapper = await mountCompare()
    expect(wrapper.findAllComponents(StationPicker).map(picker => (picker.props() as Record<string, unknown>).stationsLabel)).toEqual(['DWD stations', 'DWD stations'])
  })
})

describe('a place', () => {
  it('chosen before the list of stations is in gets its station when the list is: nothing is lost to the order', async () => {
    let open!: () => void
    gate = new Promise<void>((resolve) => {
      open = resolve
    })
    const wrapper = await mountCompare('?side=dwd/observation/01975')
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await nextTick()
    expect(wrapper.findAllComponents(CompareSide)[1]!.text()).toContain('Loading the stations')
    // the place has no station yet, so the link has side A alone
    expect(queryOfRoute().side).toBe('dwd/observation/01975')
    open()
    await shown(wrapper)
    // the closest station that reports within 50 km is München-Stadt (44 km); the place is in the link, beside it
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/03379']))
    await vi.waitFor(() => expect(queryOfRoute().placeName).toEqual(['', 'Bad Tölz']))
    expect(byId(wrapper, 'compare-honesty').text()).toContain('B: Bad Tölz, represented by the station München-Stadt (03379)')
  })

  it('has the distance of the station in use, not of the closest one, where the reader chose another station under the place', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/01975&side=dwd/observation/05792&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=47.7610,11.5596')
    await shown(wrapper)
    const place = byId(wrapper, 'compare-place-b')
    const zugspitze = distanceKm({ latitude: 47.761, longitude: 11.5596 }, { latitude: 47.4209, longitude: 10.9847 })
    const munich = distanceKm({ latitude: 47.761, longitude: 11.5596 }, { latitude: 48.1632, longitude: 11.5429 })
    expect(zugspitze).not.toBeCloseTo(munich, 0)
    expect(place.find('[role="status"]').text()).toBe(`Bad Tölz: station Zugspitze (05792), ${formatDistance(zugspitze, 'en')} away.`)
    expect(byId(wrapper, 'compare-honesty').text()).toContain(`B: Bad Tölz, represented by the station Zugspitze (05792), ${formatDistance(zugspitze, 'en')} away`)
  })
})

describe('the Save control of a side (GH-4793)', () => {
  it('is beside the station of a side, and beside the place where the side has one: the place is what is kept', async () => {
    clearNuxtState('saved-places')
    const wrapper = await mountCompare('?side=dwd/observation/01975')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-side-a').find('[data-testid="save-place"]').exists()).toBe(true))
    const a = byId(wrapper, 'compare-side-a')
    expect(a.find('[data-testid="save-place"]').attributes('aria-label')).toMatch(/^Save place: /)
    await a.find('[data-testid="save-place"]').trigger('click')
    expect(useSavedPlaces().places.value[0]).toMatchObject({ kind: 'station', station: { provider: 'dwd', network: 'observation', id: '01975' } })
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)).toHaveLength(2))
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await shown(wrapper)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').find('[data-testid="save-place"]').exists()).toBe(true))
    await byId(wrapper, 'compare-place-b').find('[data-testid="save-place"]').trigger('click')
    expect(useSavedPlaces().places.value[1]).toMatchObject({ kind: 'town', name: 'Bad Tölz' })
  })
})

describe('a place and its station', () => {
  it('takes the closest station whose record covers 20 years of the period, and says which closer station it passed over', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/01975')
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)).toHaveLength(2))
    // Dietramszell (8 km) began in 2004 and Bichl (13 km) this year: München-Stadt (44 km) is the one with the years
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)[1]!.exists()).toBe(true))
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await shown(wrapper)
    const status = byId(wrapper, 'compare-place-b').find('[role="status"]').text()
    expect(status).toMatch(/^Bad Tölz: station München-Stadt \(03379\), \d\d km away\. The closer station Dietramszell \(19913\), \d+(?:\.\d)? km away, has too short a temperature record for 1991–2020\.$/)
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/03379']))
  })

  it('follows a change of the years where the page found the station, and keeps the one the reader chose', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/01975')
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await shown(wrapper)
    await byId(wrapper, 'compare-first-year').setValue('2006')
    await byId(wrapper, 'compare-last-year').setValue('2025')
    // Dietramszell covers 2006 to 2025 whole: it is the closest with the years now, and no closer one was passed over
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/19913']), { timeout: 4000 })
    expect(byId(wrapper, 'compare-place-b').find('[role="status"]').text()).toMatch(/^Bad Tölz: station Dietramszell \(19913\), \d+(?:\.\d)? km away\.$/)
    // a station chosen under the place is the reader's, however short its record: the years do not move it
    await byId(wrapper, 'compare-place-b').findAll('button').find(button => button.attributes('aria-label')?.includes('Bichl'))!.trigger('click')
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/19912']))
    await byId(wrapper, 'compare-first-year').setValue('2007')
    await byId(wrapper, 'compare-last-year').setValue('2026')
    await vi.waitFor(() => expect(asked.at(-1)!.timestamp).toBe('2007/2026'), { timeout: 4000 })
    expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/19912'])
  })

  it('keeps the station of a place where a year field is emptied or half typed: there is no period to judge by until there is one', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/01975')
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await shown(wrapper)
    await byId(wrapper, 'compare-first-year').setValue('2006')
    await byId(wrapper, 'compare-last-year').setValue('2025')
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/19913']), { timeout: 4000 })
    await byId(wrapper, 'compare-first-year').setValue('')
    await new Promise(resolve => setTimeout(resolve, 900))
    expect(byId(wrapper, 'compare-years-invalid').exists()).toBe(true)
    expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/19913'])
    expect(byId(wrapper, 'compare-place-b').find('[role="status"]').text()).not.toContain('1991–2020')
  })

  it('opens a link with the stations it was made with, whatever the years would now choose', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/01975&side=dwd/observation/03379&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=47.7610,11.5596&period=2006/2025')
    await shown(wrapper)
    expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/03379'])
    expect(byId(wrapper, 'compare-place-b').find('[role="status"]').text()).toMatch(/^Bad Tölz: station München-Stadt \(03379\), \d\d km away\.$/)
  })

  it('says why there are no figures where no station has a record long enough, and uses the closest', async () => {
    // Zugspitze alone is within reach of this point, and began in 2008
    const wrapper = await mountCompare('?side=dwd/observation/01975')
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', { ...BAD_TOELZ, name: 'Ehrwald', latitude: 47.4, longitude: 10.95 })
    await shown(wrapper)
    expect(byId(wrapper, 'compare-place-b').find('[role="status"]').text()).toMatch(/^Ehrwald: no station within 50 km that still reports has a record long enough for 1991–2020\. The closest, Zugspitze \(05792\), \d+(?:\.\d)? km away, is used; its record is too short for most of the figures\.$/)
    expect(byId(wrapper, 'compare-note-temperatureMean').exists()).toBe(true)
  })

  it('names the station in use where the reader chose it beyond the reach of 50 km, not the reach as the reason there is none', async () => {
    // Salzburg is about 100 km from München-Stadt and farther from every other station of the list
    const wrapper = await mountCompare('?side=dwd/observation/01975&side=dwd/observation/03379&placeName=&placeName=Salzburg&placeAt=&placeAt=47.8,13.04')
    await shown(wrapper)
    const status = byId(wrapper, 'compare-place-b').find('[role="status"]').text()
    expect(status).toMatch(/^Salzburg: station München-Stadt \(03379\), 1\d\d km away\.$/)
  })

  it('names no station for a place whose station of the link is not in the list: the page says so beside the side', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/01975&side=dwd/observation/99999&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=47.7610,11.5596')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-unknown-b').exists()).toBe(true))
    expect(byId(wrapper, 'compare-place-b').find('[role="status"]').text()).toBe('')
  })

  it('says that the list of stations could not be loaded, not that no station is near, where a place is chosen while it is down', async () => {
    stationsStatus = 500
    const wrapper = await mountCompare('?side=dwd/observation/01975')
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').exists()).toBe(true))
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').find('[role="status"]').text()).toBe('The stations with monthly values could not be loaded.'))
  })
})

describe('two stations of a link', () => {
  it('asks once for both, by year and month, over the standard years', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    expect(asked).toHaveLength(1)
    expect(asked[0]).toMatchObject({ provider: 'dwd', network: 'observation', stations: '01975,03379', timestamp: '1991/2020', aggregate: 'mean', by: 'year,month' })
    expect(asked[0]!.parameters!.split(',')).toHaveLength(7)
  })

  it('names both stations with their heights, how far apart they are and the years they have, in a block that is always there', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    const honesty = byId(wrapper, 'compare-honesty').text().replace(/\s+/g, ' ')
    expect(honesty).toContain('A: München-Stadt (station 03379), 515 m above sea level.')
    expect(honesty).toContain('B: Hamburg-Fuhlsbüttel (station 01975), 11 m above sea level.')
    expect(honesty).toContain('Years 1991–2020. Years in which both have all twelve months: 30 of 30.')
    expect(honesty).toContain('A stands 504 m higher than B.')
    expect(honesty).toContain('not homogenised')
    expect(byId(wrapper, 'compare-method-link').attributes('href')).toBe('/methods#compare')
  })

  it('puts two lines above the table and the rest of what was compared behind Details, which is a closed native disclosure', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    const brief = byId(wrapper, 'compare-brief-stations')
    expect(brief.text()).toBe('A München-Stadt B Hamburg-Fuhlsbüttel')
    expect(byId(wrapper, 'compare-brief').text()).toBe('Shared years 1991–2020: 30 of 30. A stands 504 m higher than B.')
    const details = byId(wrapper, 'compare-details')
    expect(details.element.tagName).toBe('DETAILS')
    expect(details.attributes('open')).toBeUndefined()
    expect(byId(wrapper, 'compare-details-summary').text()).toBe('Details')
    // the full block is in it, the file has it all
    expect(details.text()).toContain('A: München-Stadt (station 03379), 515 m above sea level.')
    expect(details.text()).toContain('not homogenised')
    // nothing was left out: nothing stands outside it
    expect(byId(wrapper, 'compare-left').exists()).toBe(false)
  })

  it('keeps what changes how the numbers may be read outside Details: the years a side lacks, and the measures with too few years', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/03379&side=dwd/observation/05792')
    await shown(wrapper)
    const left = byId(wrapper, 'compare-left')
    expect(left.text()).toContain('B lacks months in these years: 1991')
    expect(left.text()).toContain('Too few shared years for a figure (20 are needed)')
    expect(byId(wrapper, 'compare-details').find('[data-testid="compare-left"]').exists()).toBe(false)
  })

  it('marks A and B the same everywhere: the brief line, the heads of the table, the legend of each chart and the headings of the sides', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    const marks = (selector: string) => wrapper.findAll(`${selector} .compare-key`).map(key => `${key.attributes('data-side')} ${key.text()}`)
    expect(marks('[data-testid="compare-brief-stations"]')).toEqual(['A A München-Stadt', 'B B Hamburg-Fuhlsbüttel'])
    expect(marks('[data-testid="compare-table"] thead')).toEqual(['A A München-Stadt', 'B B Hamburg-Fuhlsbüttel'])
    expect(marks('[data-testid="compare-side-a"] h3')).toEqual(['A Side A'])
    expect(marks('[data-testid="compare-side-b"] h3')).toEqual(['B Side B'])
    // each chart has its legend in its heading row, drawn as the chart: lines for the temperatures, bars for the totals
    const legends = wrapper.findAll('[data-testid="compare-chart-legend"]')
    expect(legends).toHaveLength(7)
    expect(legends[0]!.findAll('.compare-key').map(key => key.text())).toEqual(['A München-Stadt', 'B Hamburg-Fuhlsbüttel'])
    expect(wrapper.find('[data-testid="compare-chart-precipitation"] [data-testid="compare-chart-legend"] defs pattern').exists()).toBe(true)
    expect(wrapper.find('[data-testid="compare-chart-temperatureMean"] [data-testid="compare-chart-legend"] defs pattern').exists()).toBe(false)
  })

  it('writes a row for each of the seven measures with the figures of A, B and B - A, made by the roll-up', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    const records = recordsOfAnswer(statisticsAnswer(['03379', '01975'], { timestamp: '1991/2020' }), ['03379', '01975'])
    const rollups = rollUpAll([records.months.get('03379')!, records.months.get('01975')!], { from: 1991, to: 2020 })
    expect(overlapOf(rollups, { from: 1991, to: 2020 }).shared).toBe(30)
    const rows = wrapper.findAll('[data-testid="compare-table"] tbody tr')
    expect(rows).toHaveLength(COMPARE_MEASURES.length)
    const temperature = rollups[0]!
    const cells = rows[0]!.findAll('td').map(cell => cell.text())
    expect(cells[0]).toBe(temperature.year[0]!.toFixed(1))
    expect(cells[1]).toBe(temperature.year[1]!.toFixed(1))
    expect(cells[2]!.replace('\u00A0', ' ')).toContain(`${temperature.year[1]! > temperature.year[0]! ? '+' : ''}${(temperature.year[1]! - temperature.year[0]!).toFixed(1)} K`)
    // the sign is spelled out for a screen reader
    expect(rows[0]!.find('td.font-medium .sr-only').text()).toMatch(/^B is \d\.\d K (higher|lower) than A$/)
    expect(rows[0]!.find('th').text()).toContain('Air temperature, mean of the year')
  })

  it('draws a chart of the twelve months for each measure, with its values in a table behind it', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    expect(wrapper.findAll('[data-testid="compare-chart-svg"]')).toHaveLength(7)
    expect(wrapper.find('[data-testid="compare-chart-svg"]').attributes('role')).toBe('img')
    expect(wrapper.find('[data-testid="compare-chart-svg"]').attributes('aria-label')).toContain('Air temperature, mean of the month, °C: twelve months, A (München-Stadt) and B (Hamburg-Fuhlsbüttel).')
    expect(wrapper.findAll('[data-testid="compare-charts"] button').length).toBeGreaterThanOrEqual(7)
  })

  it('shows the credit line and what was done to the data under the result', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    expect(byId(wrapper, 'compare-credit').text()).toContain('Source: Deutscher Wetterdienst')
    expect(byId(wrapper, 'compare-credit').text()).toContain('calculated')
  })

  it('announces the result to a screen reader', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-status').text()).toBe('Comparison loaded. Years both have: 30 of 30.'))
  })
})

describe('the data a pair lacks', () => {
  it('shows no figure for a pair with too few shared years, says how many they share and why, and still the honesty block', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/03379&side=dwd/observation/05792')
    await shown(wrapper)
    const note = byId(wrapper, 'compare-note-temperatureMean')
    // the Zugspitze has full years from 2009 to 2020
    expect(note.text()).toBe('No figure: shared years 12, at least 20 are needed.')
    expect(wrapper.findAll('[data-testid="compare-cell-none"]')).toHaveLength(21)
    expect(wrapper.findAll('[data-testid="compare-cell-a"]')).toHaveLength(0)
    expect(byId(wrapper, 'compare-honesty').text()).toContain('Years 1991–2020. Years in which both have all twelve months: 12 of 30.')
    expect(byId(wrapper, 'compare-honesty').text()).toContain('B lacks months in these years: 1991, 1992, 1993, 1994, 1995, 1996, 1997, 1998 and 10 more.')
    expect(byId(wrapper, 'compare-status').text()).toBe('Comparison loaded. Too few shared years for a figure: 12 of 30.')
    // no chart is drawn of nothing, and the page says so
    expect(wrapper.findAll('[data-testid="compare-chart-svg"]')).toHaveLength(0)
    expect(byId(wrapper, 'compare-no-charts').text()).toBe('No charts: no measure has enough shared years for a figure.')
  })

  it('leaves a year out for both where one side has a month missing, and says which year', async () => {
    respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp!, gaps: { '01975': [[1999, 7]] } })
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    expect(byId(wrapper, 'compare-honesty').text()).toContain('Years 1991–2020. Years in which both have all twelve months: 29 of 30.')
    expect(byId(wrapper, 'compare-honesty').text()).toContain('B lacks months in these years: 1999.')
  })

  it('says that a side has no values at all in the years, and shows no comparison', async () => {
    respond = query => statisticsAnswer(query.stations!.split(',').filter(id => id !== '01975'), { timestamp: query.timestamp! })
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-no-values-b').exists()).toBe(true))
    expect(byId(wrapper, 'compare-no-values-b').text()).toBe('B (Hamburg-Fuhlsbüttel) has no monthly values in these years.')
    expect(byId(wrapper, 'compare-table').exists()).toBe(false)
  })

  it('asks again for the station an answer that ran out of time did not read, and shows both', async () => {
    let first = true
    respond = (query) => {
      const partial = first
      first = false
      return statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp!, unread: partial ? ['03379'] : [] })
    }
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    expect(asked.map(query => query.stations)).toEqual(['01975,03379', '03379'])
    expect(byId(wrapper, 'compare-partial').exists()).toBe(false)
  })

  it('says which station did not arrive, with Retry, where the second asking fails (a station too slow alone is a 504, not a partial answer)', async () => {
    failWith = 504
    respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp!, unread: ['03379'] })
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-partial').exists()).toBe(true))
    expect(byId(wrapper, 'compare-partial').text()).toContain('DWD took too long for A (München-Stadt). Try again.')
    // no difference until both are in
    expect(byId(wrapper, 'compare-table').exists()).toBe(false)
    expect(byId(wrapper, 'compare-honesty').exists()).toBe(false)
  })
})

describe('an outage', () => {
  it('is told as one, with Retry, and is not kept: a station that has no series because DWD did not deliver its files is no station without values', async () => {
    respond = query => statisticsAnswer(query.stations!.split(',').filter(id => id !== '01975'), { timestamp: query.timestamp!, outage: true })
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-outage').exists()).toBe(true))
    expect(byId(wrapper, 'compare-outage').text()).toContain('This is an outage and no gap in the record')
    expect(byId(wrapper, 'compare-no-values-b').exists()).toBe(false)
    respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp! })
    await byId(wrapper, 'compare-outage').find('button').trigger('click')
    await shown(wrapper)
    expect(asked).toHaveLength(2)
  })

  it('says so in the honesty block of a comparison that has both sides, with Retry, and asks again rather than serve the answer kept', async () => {
    respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp!, outage: true })
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    expect(byId(wrapper, 'compare-honesty').text()).toContain('This is an outage and no gap in the record')
    respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp! })
    await byId(wrapper, 'compare-outage-retry').trigger('click')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-honesty').text()).not.toContain('outage'))
    expect(asked).toHaveLength(2)
  })
})

describe('a failure', () => {
  it('is told as one, with Retry, and the comparison comes with the next asking', async () => {
    status = 502
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-failed').exists()).toBe(true))
    expect(byId(wrapper, 'compare-failed').attributes('role')).toBe('alert')
    status = 200
    await byId(wrapper, 'compare-failed').find('button').trigger('click')
    await shown(wrapper)
  })

  it('is asked for again when the connection returns (GH-4866)', async () => {
    status = 502
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-failed').exists()).toBe(true))
    expect(byId(wrapper, 'compare-failed').attributes('role')).toBe('alert')
    status = 200
    window.dispatchEvent(new Event('online'))
    await shown(wrapper)
  })

  it('keeps a comparison on the screen where the asking on reconnect fails (GH-4866)', async () => {
    failWith = 504
    respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp!, unread: ['03379'] })
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-partial').exists()).toBe(true))
    const before = asked.length
    window.dispatchEvent(new Event('online'))
    await vi.waitFor(() => expect(asked.length).toBeGreaterThan(before))
    await flushPromises()
    expect(byId(wrapper, 'compare-partial').exists()).toBe(true)
    expect(byId(wrapper, 'compare-failed').exists()).toBe(false)
  })

  it('takes an answer with an outage on reconnect where no comparison was on the screen (GH-4866)', async () => {
    failWith = 504
    respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp!, unread: ['03379'] })
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-partial').exists()).toBe(true))
    failWith = 0
    status = 200
    respond = query => ({ ...statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp! }) as object, metadata: { warnings: [{ code: 'file-skipped', message: 'DWD did not deliver a file.' }] } })
    window.dispatchEvent(new Event('online'))
    await shown(wrapper)
    expect(byId(wrapper, 'compare-partial').exists()).toBe(false)
  })

  it('gives up a list of stations that never comes, and asks again with Retry (GH-5094)', async () => {
    gate = new Promise(() => {})
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
    onTestFinished(() => void vi.useRealTimers())
    const wrapper = await mountCompare()
    await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-stations-failed').exists()).toBe(true))
    expect(wrapper.text()).not.toContain('No answer came')
    gate = null
    await byId(wrapper, 'compare-stations-failed').find('button').trigger('click')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-stations-failed').exists()).toBe(false))
  })

  it('tells that the list of stations could not be loaded, with Retry', async () => {
    stationsStatus = 500
    const wrapper = await mountCompare()
    await vi.waitFor(() => expect(byId(wrapper, 'compare-stations-failed').exists()).toBe(true))
    expect(byId(wrapper, 'compare-stations-failed').text()).toContain('The stations with monthly values could not be loaded.')
  })
})

describe('the years', () => {
  it('are asked for once they have rested: each step of a spinner is a valid period and none is a request', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    for (const year of ['1990', '1985', '1981'])
      await byId(wrapper, 'compare-first-year').setValue(year)
    await vi.waitFor(() => expect(asked.at(-1)!.timestamp).toBe('1981/2020'))
    // the roll-up is over the years that were read, never over the fields' while they are on their way
    expect(asked).toHaveLength(2)
  })

  it('are asked for as chosen, and no request is made for a period that is too short', async () => {
    const wrapper = await mountCompare(`${MUNICH_HAMBURG}&period=1981/2010`)
    await shown(wrapper)
    expect(asked[0]!.timestamp).toBe('1981/2010')
    await byId(wrapper, 'compare-last-year').setValue('1995')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-years-invalid').exists()).toBe(true))
    expect(asked).toHaveLength(1)
    expect(byId(wrapper, 'compare-no-period').exists()).toBe(true)
  })

  it('go back to the standard ones with a button that is only there where they are not the standard', async () => {
    const wrapper = await mountCompare(`${MUNICH_HAMBURG}&period=1981/2010`)
    await shown(wrapper)
    await byId(wrapper, 'compare-reset-years').trigger('click')
    await vi.waitFor(() => expect(asked.at(-1)!.timestamp).toBe('1991/2020'))
    await vi.waitFor(() => expect(byId(wrapper, 'compare-reset-years').exists()).toBe(false))
    await vi.waitFor(() => expect(queryOfRoute().period).toBeUndefined())
  })
})

describe('the address', () => {
  it('keeps the sides in their order and the order is swapped by Swap', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    expect(queryOfRoute().side).toEqual(['dwd/observation/03379', 'dwd/observation/01975'])
    await byId(wrapper, 'compare-swap').trigger('click')
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/03379']))
    // the letters follow: Hamburg is A now, and the statistics of the pair are the ones kept for the visit
    await vi.waitFor(() => expect(byId(wrapper, 'compare-honesty').text()).toContain('A: Hamburg-Fuhlsbüttel (station 01975)'))
    expect(asked).toHaveLength(1)
  })

  it('writes a change and its undo in a row as they were made: the second does not wait for the first write to settle', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    const swap = byId(wrapper, 'compare-swap')
    await swap.trigger('click')
    await swap.trigger('click')
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/03379', 'dwd/observation/01975']))
    await new Promise(resolve => setTimeout(resolve, 300))
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/03379', 'dwd/observation/01975']))
    expect(byId(wrapper, 'compare-honesty').text()).toContain('A: München-Stadt (station 03379)')
  })

  it('writes the table view, which shows the months as tables in place of the charts, and reads it back', async () => {
    const wrapper = await mountCompare(`${MUNICH_HAMBURG}&view=table`)
    await shown(wrapper)
    expect(wrapper.findAll('[data-testid="compare-chart-svg"]')).toHaveLength(0)
    expect(wrapper.findAll('[data-testid^="compare-months-"]')).toHaveLength(7)
    expect(byId(wrapper, 'compare-months-precipitation').find('table caption').text()).toBe('Precipitation, total of the month, mm: the months of the year, mean over the years both have')
    expect(byId(wrapper, 'compare-months-precipitation').findAll('tbody tr')).toHaveLength(12)
    expect(queryOfRoute().view).toBe('table')
    await wrapper.find('[data-testid="compare-view"] [role="radio"]').trigger('click')
    await vi.waitFor(() => expect(queryOfRoute().view).toBeUndefined())
    expect(wrapper.findAll('[data-testid="compare-chart-svg"]')).toHaveLength(7)
  })
})

describe('a load given up (GH-5211)', () => {
  it('stops, shows no figures and offers Retry, which asks again', async () => {
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    respond = async (query) => {
      await held
      return statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp! })
    }
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(asked).toHaveLength(1))
    // the button comes after a few seconds
    const cancel = await vi.waitFor(() => wrapper.get('[data-testid="loading-cancel"]'), { timeout: 8000 })
    const abort = vi.spyOn(AbortController.prototype, 'abort')
    await cancel.trigger('click')
    await flushPromises()
    expect(abort).toHaveBeenCalled()
    abort.mockRestore()
    expect(byId(wrapper, 'compare-cancelled').text()).toContain('Loading cancelled.')
    expect(byId(wrapper, 'compare-loading').exists()).toBe(false)
    expect(byId(wrapper, 'loading-live').text()).toBe('Loading cancelled.')
    expect(document.activeElement).toBe(byId(wrapper, 'compare-cancelled').get('button').element)
    release()
    await flushPromises()
    expect(byId(wrapper, 'compare-table').exists()).toBe(false)

    await byId(wrapper, 'compare-cancelled').get('button').trigger('click')
    await shown(wrapper)
    expect(asked).toHaveLength(2)
  }, 20_000)
})

// A load that the reader's next step leaves behind is stopped, also where the next selection asks nothing (GH-5213)
describe('a load left behind (GH-5213)', () => {
  const pick = (wrapper: Wrapper, side: number, station_id: string) => wrapper.findAllComponents(CompareSide)[side]!.vm.$emit('pickStation', { station_id })

  async function loadingAfterAPairShown() {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    onTestFinished(() => release())
    respond = async (query) => {
      await held
      return statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp! })
    }
    const abort = vi.spyOn(AbortController.prototype, 'abort')
    onTestFinished(() => abort.mockRestore())
    pick(wrapper, 1, '00433')
    await vi.waitFor(() => expect(asked).toHaveLength(2))
    abort.mockClear()
    return { wrapper, abort }
  }

  it('is aborted where the next pair is one the page holds', async () => {
    const { wrapper, abort } = await loadingAfterAPairShown()
    pick(wrapper, 1, '01975')
    await flushPromises()
    expect(abort).toHaveBeenCalled()
    await shown(wrapper)
    expect(asked).toHaveLength(2)
  })

  it('is aborted where the next selection is none it can ask for: one station on both sides', async () => {
    const { wrapper, abort } = await loadingAfterAPairShown()
    pick(wrapper, 1, '03379')
    await flushPromises()
    expect(abort).toHaveBeenCalled()
  })
})

// A station of the list under a place is chosen outside the picker, whose position still asked for is not used (GH-5229)
describe('a station chosen under a place while the browser is still asked for the position', () => {
  it('stays: the position that arrives later does not replace it', async () => {
    let fix: (() => void) | undefined
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition: (success: (position: unknown) => void) => {
      fix = () => success({ coords: { latitude: 53.63, longitude: 9.99 } })
    } } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    const wrapper = await mountCompare('?side=dwd/observation/00433&side=dwd/observation/03379&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=47.7610,11.5596')
    await shown(wrapper)
    await byId(wrapper, 'compare-side-b').get('[data-testid="use-my-location-button"]').trigger('click')
    await vi.waitFor(() => expect(fix).toBeDefined())
    await byId(wrapper, 'compare-place-b').findAll('button').find(button => button.attributes('aria-label')?.includes('Bichl'))!.trigger('click')
    const chosen = ['dwd/observation/00433', 'dwd/observation/19912']
    // the choice reaches the address when the page has taken it, however long that takes
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(chosen), { timeout: 5000 })
    fix!()
    // time for the position to replace it, were it not dropped
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(queryOfRoute().side).toEqual(chosen)
  })

  it('leaves an estimate chosen meanwhile', async () => {
    let fix: (() => void) | undefined
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition: (success: (position: unknown) => void) => {
      fix = () => success({ coords: { latitude: 53.63, longitude: 9.99 } })
    } } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    const wrapper = await mountCompare('?side=dwd/observation/00433&side=dwd/observation/03379&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=47.7610,11.5596')
    await shown(wrapper)
    await byId(wrapper, 'compare-side-b').get('[data-testid="use-my-location-button"]').trigger('click')
    await vi.waitFor(() => expect(fix).toBeDefined())
    await byId(wrapper, 'compare-way').findAll('[role="radio"]').find(radio => radio.text() === 'Estimate for this place')!.trigger('click')
    const chosen = ['dwd/observation/00433', 'dwd/observation/estimate']
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(chosen), { timeout: 5000 })
    fix!()
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(queryOfRoute().side).toEqual(chosen)
  })
})

describe('the position of the reader, worldwide', () => {
  const station = (station_id: string, name: string, latitude: number, wmo_id: string | null, elevation: number, from = 1950) => ({ station_id, name, region: null, latitude, longitude: 11.5596, elevation, wmo_id, start_timestamp: `${from}-01-01T00:00:00+00:00`, end_timestamp: null })

  async function locateSideB(sideA = 'GM000010963') {
    respond = query => ghcnStatisticsAnswer(query)
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition: (success: (position: unknown) => void) => success({ coords: { latitude: 47.76, longitude: 11.56 } }) } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    const wrapper = await mountCompare(`?side=noaa/ghcn/${sideA}&period=1991/2020`)
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)[1]!.props('stations')).toHaveLength(3))
    await byId(wrapper, 'compare-side-b').get('[data-testid="use-my-location-button"]').trigger('click')
    return wrapper
  }

  it('takes the closest station where the nearest weather station is too high, and not a farther one', async () => {
    ghcnStations = [station('GME00000001', 'GAUGE', 47.78, null, 500), station('GM000010962', 'PEAK', 47.85, '10962', 1800), station('GM000010963', 'FAR', 48.1, '10963', 520)]
    await locateSideB()
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['noaa/ghcn/GM000010963', 'noaa/ghcn/GME00000001']), { timeout: 5000 })
  })

  it('takes the station a town there would take, and says why a closer one is passed over', async () => {
    ghcnStations = [station('GME00000002', 'NEWGAUGE', 47.77, null, 500, 2015), station('GME00000001', 'GAUGE', 47.8, null, 500), station('GM000010963', 'NEWWEATHER', 47.9, '10963', 500, 2015)]
    const wrapper = await locateSideB()
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['noaa/ghcn/GM000010963', 'noaa/ghcn/GME00000001']), { timeout: 5000 })
    await vi.waitFor(() => expect(byId(wrapper, 'compare-side-b').text()).toContain('has too short a record'))
  })

  it('says the record, not the WMO number, where the weather station taken is the closest with a long enough record', async () => {
    ghcnStations = [station('GME00000002', 'NEWGAUGE', 47.77, null, 500, 2015), station('GM000010963', 'WEATHER', 47.85, '10963', 510), station('GM000010964', 'FAR', 48.1, null, 500)]
    const wrapper = await locateSideB('GM000010964')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-side-b').text()).toContain('has too short a record'), { timeout: 5000 })
    expect(byId(wrapper, 'compare-side-b').text()).not.toContain('rain only')
    // the same years written again are no other years
    await byId(wrapper, 'compare-first-year').setValue('')
    await byId(wrapper, 'compare-first-year').setValue('1991')
    await new Promise(resolve => setTimeout(resolve, 600))
    expect(byId(wrapper, 'compare-side-b').text()).toContain('has too short a record')
  })
})

describe('the position of the reader, with DWD (GH-5415)', () => {
  const station = (station_id: string, name: string, latitude: number, from: number) => ({ ...compareStationsAnswer().stations[0]!, station_id, name, latitude, longitude: 11.5596, start_timestamp: `${from}-01-01T00:00:00+00:00`, end_timestamp: null })

  async function locateSideB(latitude: number, ...near: ReturnType<typeof station>[]) {
    moreStations = near
    Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition: (success: (position: unknown) => void) => success({ coords: { latitude, longitude: 11.56 } }) } })
    Object.defineProperty(navigator, 'permissions', { configurable: true, value: { query: async () => ({ state: 'prompt' }) } })
    onTestFinished(() => {
      delete (navigator as any).geolocation
      delete (navigator as any).permissions
      clearNuxtState(['wd-location-position', 'wd-location-busy'])
    })
    const wrapper = await mountCompare('?side=dwd/observation/01975&period=1991/2020')
    await vi.waitFor(() => expect((wrapper.findAllComponents(CompareSide)[1]!.props('stations') as unknown[]).length).toBeGreaterThan(2))
    await byId(wrapper, 'compare-side-b').get('[data-testid="use-my-location-button"]').trigger('click')
    return wrapper
  }

  it('takes the station a town there would take, past a closer one with too short a record', async () => {
    const wrapper = await locateSideB(47.76, station('90001', 'Neu', 47.77, 2015), station('90002', 'Alt', 47.8, 1950))
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/90002']), { timeout: 5000 })
    await vi.waitFor(() => expect(byId(wrapper, 'compare-side-b').text()).toContain('has too short a record'))
    // what was told is of the years it was asked for: it stays where they are written again, and goes with other years
    await byId(wrapper, 'compare-first-year').setValue('')
    await byId(wrapper, 'compare-first-year').setValue('1991')
    await new Promise(resolve => setTimeout(resolve, 600))
    expect(byId(wrapper, 'compare-side-b').text()).toContain('has too short a record')
    await byId(wrapper, 'compare-first-year').setValue('2001')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-side-b').text()).not.toContain('too short a record'))
  })

  it('says that no station within reach has a long enough record', async () => {
    // south of every other station of the list: none with a long record is within reach
    const wrapper = await locateSideB(47, station('90001', 'Neu', 47.01, 2015))
    await vi.waitFor(() => expect(byId(wrapper, 'compare-side-b').text()).toContain('has a record long enough for 1991–2020'), { timeout: 5000 })
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/90001']))
  })
})

const FOUR = '?side=dwd/observation/03379&side=dwd/observation/01975&side=dwd/observation/00433&side=dwd/observation/05792'
const THREE = '?side=dwd/observation/03379&side=dwd/observation/01975&side=dwd/observation/00433'

describe('the comparison of three and four sides (GH-4871)', () => {
  it('asks once for all of them, and shows a column for each with the difference from the reference under it', async () => {
    const wrapper = await mountCompare(THREE)
    await shown(wrapper)
    expect(asked).toHaveLength(1)
    expect(asked[0]!.stations).toBe('00433,01975,03379')
    const heads = wrapper.findAll('[data-testid="compare-table"] thead th').map(head => head.text())
    expect(heads).toHaveLength(4)
    expect(heads[1]).toContain('reference')
    expect(heads[2]).toContain('B − A')
    expect(heads[3]).toContain('C − A')
    // the made-up Hamburg is 0.4 K colder than Munich
    expect(wrapper.find('[data-testid="compare-row-temperatureMean"] [data-testid="compare-cell-b"] .sr-only').text()).toBe('B is 0.4 K lower than A')
    expect(byId(wrapper, 'compare-swap').exists()).toBe(false)
  })

  it('takes the differences from the side the link names', async () => {
    const wrapper = await mountCompare(`${THREE}&ref=b`)
    await shown(wrapper)
    expect(wrapper.find('[data-testid="compare-row-temperatureMean"] [data-testid="compare-cell-a"] .sr-only').text()).toBe('A is 0.4 K higher than B')
    expect(queryOfRoute().ref).toBe('b')
  })

  it('says how many years each added side costs', async () => {
    const wrapper = await mountCompare(FOUR)
    await shown(wrapper)
    // Zugspitze has twelve full years of 1991-2020
    expect(byId(wrapper, 'compare-left').text()).toContain('Shared years of A and B: 30. With C (Berlin-Tempelhof): 30. With D (Zugspitze): 12.')
  })

  it('adds a side up to four and takes it away again, keeping what was compared', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    await byId(wrapper, 'compare-add').trigger('click')
    expect(byId(wrapper, 'compare-side-c').exists()).toBe(true)
    // a side still to be chosen changes nothing of the comparison and asks for nothing
    expect(byId(wrapper, 'compare-table').exists()).toBe(true)
    expect(asked).toHaveLength(1)
    await byId(wrapper, 'compare-add').trigger('click')
    expect(byId(wrapper, 'compare-add').exists()).toBe(false)
    await byId(wrapper, 'compare-remove-d').trigger('click')
    await byId(wrapper, 'compare-remove-c').trigger('click')
    expect(byId(wrapper, 'compare-remove-a').exists()).toBe(false)
    expect(byId(wrapper, 'compare-swap').exists()).toBe(true)
    expect(byId(wrapper, 'compare-table').exists()).toBe(true)
    expect(asked).toHaveLength(1)
  })

  it('draws each side with its letter\'s mark where a slot between is empty', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/03379&side=&side=dwd/observation/00433')
    await shown(wrapper)
    const chart = byId(wrapper, 'compare-chart-temperatureMean')
    expect(chart.find('svg.compare-chart .cc-c').exists()).toBe(true)
    expect(chart.find('svg.compare-chart .cc-b').exists()).toBe(false)
    const rain = byId(wrapper, 'compare-chart-precipitation')
    // two sides are bars, the second hatched, in the chart as in its legend
    expect(rain.findAll('svg.compare-chart rect.cc-c.cc-line')).toHaveLength(12)
    expect(rain.findAll('[data-testid="compare-chart-legend"] [data-side="C"] rect[fill^="url"]')).toHaveLength(1)
    expect(rain.findAll('[data-testid="compare-chart-legend"] [data-side="A"] rect[fill^="url"]')).toHaveLength(0)
  })

  it('keeps the reference the station it was where a side before it goes, and takes A where it goes itself', async () => {
    const wrapper = await mountCompare(`${THREE}&ref=c`)
    await shown(wrapper)
    await byId(wrapper, 'compare-remove-a').trigger('click')
    await vi.waitFor(() => expect(queryOfRoute().ref).toBe('b'))
    expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/00433'])
  })

  it('takes A as the reference where the reference itself is taken away', async () => {
    const wrapper = await mountCompare(`${FOUR}&ref=b`)
    await shown(wrapper)
    await byId(wrapper, 'compare-remove-b').trigger('click')
    await vi.waitFor(() => expect(queryOfRoute().side).toHaveLength(3))
    expect(queryOfRoute().ref).toBeUndefined()
    await vi.waitFor(() => expect(wrapper.find('[data-testid="compare-table"] thead').text()).toContain('B − A'), { timeout: 5000 })
    expect(wrapper.findAll('[data-testid="compare-table"] thead th')[1]!.text()).toContain('reference')
  })

  it('takes a link that names more sides than the page has, while it is open', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    await useRouter().push(`/compare${FOUR}`)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-side-d').exists()).toBe(true))
    await vi.waitFor(() => expect(wrapper.findAll('[data-testid="compare-table"] thead th')).toHaveLength(5), { timeout: 5000 })
  })
})

describe('the differences of two sides, and a short record that would leave none of three or four (GH-4871)', () => {
  const SHORT = '?side=dwd/observation/03379&side=dwd/observation/01975&side=dwd/observation/05792'

  it('counts two sides from the reference as well, A unless the link says B', async () => {
    const wrapper = await mountCompare(`${MUNICH_HAMBURG}&ref=b`)
    await shown(wrapper)
    expect(wrapper.find('[data-testid="compare-table"] thead').text()).toContain('A − B')
    expect(byId(wrapper, 'compare-reference').exists()).toBe(true)
  })

  it('names the side that costs the years, once, and compares without it', async () => {
    const wrapper = await mountCompare(SHORT)
    await shown(wrapper)
    const short = byId(wrapper, 'compare-short')
    expect(short.text()).toContain('No figure: 20 shared years are needed, and these sides have 12. Without C (Zugspitze) there are 30.')
    expect(wrapper.findAll('[data-testid="compare-short"]')).toHaveLength(1)
    expect(wrapper.find('[data-testid^="compare-note-"]').exists()).toBe(false)
    expect(byId(wrapper, 'compare-left').exists() ? byId(wrapper, 'compare-left').text() : '').not.toContain('Too few shared years')
    expect(byId(wrapper, 'compare-no-charts').exists()).toBe(false)
    await byId(wrapper, 'compare-short-remove').trigger('click')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-status').text()).toContain('Zugspitze is no longer compared. Comparison loaded.'), { timeout: 5000 })
    expect(document.activeElement?.tagName).toBe('H2')
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/03379', 'dwd/observation/01975']))
  })

  it('offers no button where taking one side away is not enough', async () => {
    // two stations with short records
    const wrapper = await mountCompare(`${SHORT}&side=dwd/observation/19913`)
    await shown(wrapper)
    expect(byId(wrapper, 'compare-short').text()).toContain('Taking one of them away is not enough.')
    expect(byId(wrapper, 'compare-short-remove').exists()).toBe(false)
  })
})

describe('the comparison of stations worldwide (GH-5367)', () => {
  const HAMBURG_TOKYO = '?side=noaa/ghcn/GM000010147&side=noaa/ghcn/JA000047662'

  it('shows the months made from GHCN, says what is left out, and why a measure has no figure', async () => {
    respond = query => ghcnStatisticsAnswer(query)
    const wrapper = await mountCompare(HAMBURG_TOKYO)
    await shown(wrapper)
    expect(asked.map(query => query.provider)).toEqual(['noaa', 'noaa', 'noaa', 'noaa'])
    expect(byId(wrapper, 'compare-ghcn-left-out').text()).toContain('Sunshine')
    expect(byId(wrapper, 'compare-row-sunshine').exists()).toBe(false)
    expect(byId(wrapper, 'compare-note-temperatureMin').text()).toBe('No figure: January has 5 of the 24 years needed.')
    expect(byId(wrapper, 'compare-years-behind').exists()).toBe(true)
  })

  it('takes a weather station for a place before a closer one with no WMO number, and says so', async () => {
    respond = query => ghcnStatisticsAnswer(query)
    const station = (station_id: string, name: string, latitude: number, wmo_id: string | null) => ({ station_id, name, region: null, latitude, longitude: 11.5596, elevation: null, wmo_id, start_timestamp: '1950-01-01T00:00:00+00:00', end_timestamp: null })
    ghcnStations = [station('GME00000001', 'GAUGE', 47.8, null), station('GM000010962', 'WEATHER', 48.1, '10962')]
    const wrapper = await mountCompare('?side=noaa/ghcn/GM000010962')
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)[1]!.props('stations')).toHaveLength(2))
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').text()).toContain('It has a number of the World Meteorological Organization'))
    expect(byId(wrapper, 'compare-place-b').text()).toContain('the closer GAUGE')
  })

  it('takes the closest station where the weather station stands more than 150 m higher or lower', async () => {
    respond = query => ghcnStatisticsAnswer(query)
    const station = (station_id: string, name: string, latitude: number, wmo_id: string | null, elevation: number) => ({ station_id, name, region: null, latitude, longitude: 11.5596, elevation, wmo_id, start_timestamp: '1950-01-01T00:00:00+00:00', end_timestamp: null })
    ghcnStations = [station('GME00000001', 'TOWN', 47.8, null, 685), station('GM000010962', 'MOUNTAIN', 48.0, '10962', 977)]
    const wrapper = await mountCompare('?side=noaa/ghcn/GM000010962')
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)[1]!.props('stations')).toHaveLength(2))
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').text()).toContain('station TOWN'))
    expect(byId(wrapper, 'compare-place-b').text()).not.toContain('World Meteorological')
  })

  it('measures the height against the closest station, also where its record is too short', async () => {
    respond = query => ghcnStatisticsAnswer(query)
    const station = (station_id: string, name: string, latitude: number, wmo_id: string | null, elevation: number, from: number) => ({ station_id, name, region: null, latitude, longitude: 11.5596, elevation, wmo_id, start_timestamp: `${from}-01-01T00:00:00+00:00`, end_timestamp: null })
    ghcnStations = [station('GME00000002', 'NEWGAUGE', 47.76, null, 500, 2015), station('GME00000001', 'GAUGE', 47.8, null, 900, 1950), station('GM000010962', 'WEATHER', 48.0, '10962', 510, 1950)]
    const wrapper = await mountCompare('?side=noaa/ghcn/GM000010962&period=1991/2020')
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)[1]!.props('stations')).toHaveLength(3))
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').text()).toContain('station WEATHER'))
  })

  it('keeps the weather station where the one that would stand for it is too high or low as well', async () => {
    respond = query => ghcnStatisticsAnswer(query)
    const station = (station_id: string, name: string, latitude: number, wmo_id: string | null, elevation: number, from: number) => ({ station_id, name, region: null, latitude, longitude: 11.5596, elevation, wmo_id, start_timestamp: `${from}-01-01T00:00:00+00:00`, end_timestamp: null })
    ghcnStations = [station('GME00000002', 'NEWGAUGE', 47.76, null, 500, 2015), station('GME00000001', 'GAUGE', 47.8, null, 800, 1950), station('GM000010962', 'WEATHER', 48.0, '10962', 790, 1950)]
    const wrapper = await mountCompare('?side=noaa/ghcn/GM000010962&period=1991/2020')
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)[1]!.props('stations')).toHaveLength(3))
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').text()).toContain('station WEATHER'))
  })

  it('judges a record by 80 % of the years, and takes a station with no WMO number where the weather station has too few', async () => {
    respond = query => ghcnStatisticsAnswer(query)
    const station = (station_id: string, name: string, latitude: number, wmo_id: string | null, from: number) => ({ station_id, name, region: null, latitude, longitude: 11.5596, elevation: null, wmo_id, start_timestamp: `${from}-01-01T00:00:00+00:00`, end_timestamp: null })
    ghcnStations = [station('GM000010962', 'WEATHER', 48.0, '10962', 2004), station('GME00000001', 'GAUGE', 48.1, null, 1950)]
    const wrapper = await mountCompare('?side=noaa/ghcn/GM000010962&period=2001/2020')
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)[1]!.props('stations')).toHaveLength(2))
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    // 17 of the 20 years are enough for GHCN: the weather station stands for the place, with no word of a short record
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').text()).toContain('WEATHER'))
    expect(byId(wrapper, 'compare-place-b').text()).not.toContain('record')
  })

  it('names a closer station passed over for its short record, where the one taken is a weather station', async () => {
    respond = query => ghcnStatisticsAnswer(query)
    const station = (station_id: string, name: string, latitude: number, wmo_id: string | null, from: number) => ({ station_id, name, region: null, latitude, longitude: 11.5596, elevation: null, wmo_id, start_timestamp: `${from}-01-01T00:00:00+00:00`, end_timestamp: null })
    ghcnStations = [station('GM000010962', 'WEATHER', 48.0, '10962', 1950), station('GME00000001', 'GAUGE', 47.76, null, 2015)]
    const wrapper = await mountCompare('?side=noaa/ghcn/GM000010962&period=1991/2020')
    await vi.waitFor(() => expect(wrapper.findAllComponents(CompareSide)[1]!.props('stations')).toHaveLength(2))
    wrapper.findAllComponents(CompareSide)[1]!.vm.$emit('pickPlace', BAD_TOELZ)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').text()).toContain('GAUGE'))
    await vi.waitFor(() => expect(byId(wrapper, 'compare-place-b').text()).toContain('WEATHER'))
    // the object of a side's station stays while the years are typed
    const before = wrapper.findAllComponents(CompareSide)[1]!.props('station')
    await byId(wrapper, 'compare-first-year').setValue('1992')
    await vi.waitFor(() => expect(queryOfRoute().period).toBe('1992/2020'))
    expect(wrapper.findAllComponents(CompareSide)[1]!.props('station')).toBe(before)
  })

  it('tells the picker its station anew for another place, though the station is the same', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/01975&side=dwd/observation/03379')
    const side = () => wrapper.findAllComponents(CompareSide)[1]!
    const selected = () => side().findComponent({ name: 'StationPicker' }).props('selected')
    const before = selected()
    side().vm.$emit('pickPlace', BAD_TOELZ)
    await vi.waitFor(() => expect(side().props('place')).not.toBeNull())
    await vi.waitFor(() => expect(selected()).not.toBe(before))
    expect(selected()[0]!.station_id).toBe('03379')
  })

  it('empties the sides when the source is changed, and says so', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    await byId(wrapper, 'compare-source').findAll('[role="radio"]')[1]!.trigger('click')
    await vi.waitFor(() => expect(queryOfRoute()).toEqual({ source: 'ghcn' }))
    expect(byId(wrapper, 'compare-switched').text()).toBe('The sides were emptied: one comparison uses one source.')
    expect(byId(wrapper, 'compare-empty').exists()).toBe(true)
  })
})

describe('a place compared by an estimate (GH-5424)', () => {
  const PLACE = '&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=47.7610,11.5596'
  const ESTIMATE = `?side=dwd/observation/01975&side=dwd/observation/estimate${PLACE}`
  const checked = (wrapper: Wrapper) => byId(wrapper, 'compare-way').find('[aria-checked="true"]').text()
  const choose = (wrapper: Wrapper, name: string) => byId(wrapper, 'compare-way').findAll('[role="radio"]').find(radio => radio.text() === name)!.trigger('click')

  it('starts with the closest station, and compares by the estimate where the reader chooses it', async () => {
    const wrapper = await mountCompare(`?side=dwd/observation/01975&side=dwd/observation/03379${PLACE}`)
    await shown(wrapper)
    expect(checked(wrapper)).toBe('Closest station')
    expect(estimated).toEqual([])
    await choose(wrapper, 'Estimate for this place')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-table').text()).toContain('Estimate for Bad Tölz'))
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/estimate']))
    expect(estimated).toHaveLength(1)
    // the station's own frost days stay; the estimate's cell says why it is empty
    const frost = byId(wrapper, 'compare-row-frostDays')
    expect(frost.find('[data-testid="compare-cell-a"]').text()).toMatch(/^\d+$/)
    expect(frost.find('[data-testid="compare-cell-b"]').text()).toBe('No estimate')
    expect(frost.find('[data-testid="compare-cell-difference"]').text()).toContain('No figure')
    expect(byId(wrapper, 'compare-estimate-stations').text()).toContain('Stations used (3)')

    await choose(wrapper, 'Closest station')
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/03379']))
  })

  it('keeps the station the reader chose on a click on what is already chosen', async () => {
    // Hamburg is not the closest station of the place: a link, or the reader, chose it
    const wrapper = await mountCompare(`?side=dwd/observation/00433&side=dwd/observation/01975${PLACE}`)
    await shown(wrapper)
    await choose(wrapper, 'Closest station')
    await new Promise(resolve => setTimeout(resolve, 700))
    expect(queryOfRoute().side).toEqual(['dwd/observation/00433', 'dwd/observation/01975'])
  })

  it('says how many years the counts of days of a station have, where the estimate has fewer', async () => {
    estimate = { years: [1999, 2020] }
    const wrapper = await mountCompare(ESTIMATE)
    await shown(wrapper)
    expect(byId(wrapper, 'compare-note-frostDays').text()).toContain('Years: 30')
  })

  it('waits for the station list before it compares two estimates with a station', async () => {
    let letGo = () => {}
    gate = new Promise<void>(resolve => letGo = resolve)
    onTestFinished(() => {
      gate = null
      letGo()
    })
    const wrapper = await mountCompare('?side=dwd/observation/estimate&side=dwd/observation/estimate&side=dwd/observation/01975&placeName=A&placeName=B&placeName=&placeAt=47.7610,11.5596&placeAt=48.1000,11.5000&placeAt=')
    await new Promise(resolve => setTimeout(resolve, 700))
    expect(estimated).toEqual([])
    letGo()
    await shown(wrapper)
    expect(estimated).toHaveLength(2)
  })

  it('does not compare two estimates without the station of a list that did not arrive whole', async () => {
    stationsOutage = true
    moreStations = []
    const wrapper = await mountCompare('?side=dwd/observation/estimate&side=dwd/observation/estimate&side=dwd/observation/99999&placeName=A&placeName=B&placeName=&placeAt=47.7610,11.5596&placeAt=48.1000,11.5000&placeAt=')
    await new Promise(resolve => setTimeout(resolve, 700))
    expect(estimated).toEqual([])
    expect(byId(wrapper, 'compare-table').exists()).toBe(false)
  })

  it('returns to the station the reader had picked, and to the closest where that is asked for', async () => {
    estimate = { empty: true }
    // Hamburg is not the closest station of the place: a link, or the reader, chose it
    const picked = ['dwd/observation/00433', 'dwd/observation/01975']
    const wrapper = await mountCompare(`?side=dwd/observation/00433&side=dwd/observation/01975${PLACE}`)
    await shown(wrapper)
    await choose(wrapper, 'Estimate for this place')
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/00433', 'dwd/observation/estimate']), { timeout: 5000 })
    await choose(wrapper, 'Closest station')
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(picked), { timeout: 5000 })
    await choose(wrapper, 'Estimate for this place')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-estimate-back').exists()).toBe(true), { timeout: 5000 })
    await byId(wrapper, 'compare-estimate-back').trigger('click')
    await vi.waitFor(() => expect((queryOfRoute().side as string[])[1]).not.toMatch(/estimate|01975/), { timeout: 5000 })
  })

  it('offers the closest station beside the result where the server left source data out of an estimate', async () => {
    estimate = { leftOut: true }
    const wrapper = await mountCompare(ESTIMATE)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-left-out').exists()).toBe(true), { timeout: 5000 })
    expect(byId(wrapper, 'compare-left-out').text()).toContain('not where a value was rejected as implausible')
    await byId(wrapper, 'compare-left-out-closest-b').trigger('click')
    await vi.waitFor(() => expect((queryOfRoute().side as string[])[1]).not.toContain('estimate'), { timeout: 5000 })
    await vi.waitFor(() => expect(byId(wrapper, 'compare-left-out').exists()).toBe(false), { timeout: 5000 })
  })

  it('says that there is no estimate where the stations do not surround the place, and offers the closest station', async () => {
    estimate = { empty: true }
    const wrapper = await mountCompare(ESTIMATE)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-no-estimate').exists()).toBe(true), { timeout: 5000 })
    expect(byId(wrapper, 'compare-no-values-b').text()).toBe('B: there is no estimate for Bad Tölz in these years.')
    await byId(wrapper, 'compare-estimate-back').trigger('click')
    await shown(wrapper)
    expect(checked(wrapper)).toBe('Closest station')
  })

  it('warns of heights far apart, and explains a record with too few years', async () => {
    estimate = { heights: [10, 500, 900], years: [2011, 2020] }
    const wrapper = await mountCompare(ESTIMATE)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-estimate-height').exists()).toBe(true), { timeout: 5000 })
    expect(byId(wrapper, 'compare-estimate-partial').text()).toContain('only 10 of 30 years')
  })

  const SHORT_THREE = `?side=dwd/observation/03379&side=dwd/observation/01975&side=dwd/observation/estimate&placeName=&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=&placeAt=47.7610,11.5596`

  it('says of the estimated values only that they give no figure, where the stations still have counts of days', async () => {
    estimate = { years: [2011, 2020] }
    const wrapper = await mountCompare(SHORT_THREE)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-short').exists()).toBe(true), { timeout: 5000 })
    expect(byId(wrapper, 'compare-short').text()).toContain('No figure for the estimated values: 20 shared years')
    expect(byId(wrapper, 'compare-status').text()).toContain('No figure for the estimated values')
  })

  it('says plainly that there is no figure where the empty estimate leaves no comparison to show', async () => {
    estimate = { empty: true }
    const wrapper = await mountCompare(SHORT_THREE)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-short').exists()).toBe(true), { timeout: 5000 })
    expect(byId(wrapper, 'compare-short').text()).toContain('No figure: 20 shared years')
    expect(byId(wrapper, 'compare-table').exists()).toBe(false)
  })

  it('keeps the years of a station’s counts of days where the other figures are too short', async () => {
    estimate = { years: [2011, 2020] }
    const wrapper = await mountCompare(SHORT_THREE)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-short').exists()).toBe(true), { timeout: 5000 })
    expect(byId(wrapper, 'compare-note-frostDays').text()).toContain('Years: 30')
  })

  it('announces that nothing can be compared where two sides have too few years, whatever the station counts on its own', async () => {
    estimate = { years: [2011, 2020] }
    const wrapper = await mountCompare(ESTIMATE)
    await shown(wrapper)
    expect(byId(wrapper, 'compare-status').text()).toBe('Comparison loaded. Too few shared years for a figure: 10 of 30.')
  })

  it('blames no station for short years where the server left source data out', async () => {
    estimate = { years: [2011, 2020], leftOut: true }
    const wrapper = await mountCompare(SHORT_THREE)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-left-out').exists()).toBe(true), { timeout: 5000 })
    expect(byId(wrapper, 'compare-short').exists()).toBe(false)
  })

  it('does not say there is no estimate where the server left source data out', async () => {
    estimate = { empty: true, leftOut: true }
    const wrapper = await mountCompare(ESTIMATE)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-left-out').exists()).toBe(true), { timeout: 5000 })
    expect(byId(wrapper, 'compare-no-values-b').exists()).toBe(false)
  })

  it('keeps two estimates of different places apart, and says so of two of one place', async () => {
    const wrapper = await mountCompare(`?side=dwd/observation/estimate&side=dwd/observation/estimate&placeName=A&placeName=A&placeAt=47.7610,11.5596&placeAt=47.7610,11.5596`)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-same').text()).toContain('the estimate for the same place'))
    expect(estimated).toEqual([])
  })
})

describe('a place with no answer on a phone (GH-5424)', () => {
  it('stays open after the way back to the closest station, and offers no Done that does nothing', async () => {
    const restore = vi.spyOn(window, 'matchMedia').mockImplementation((query: string) => ({ matches: query.includes('max-width: 639px'), media: query, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, onchange: null, dispatchEvent: () => false }) as MediaQueryList)
    onTestFinished(() => restore.mockRestore())
    estimate = { empty: true }
    const wrapper = await mountCompare('?side=dwd/observation/01975&side=dwd/observation/estimate&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=47.7610,11.5596')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-no-estimate').exists()).toBe(true), { timeout: 5000 })
    expect(byId(wrapper, 'compare-done-b').exists()).toBe(false)
    await byId(wrapper, 'compare-estimate-back').trigger('click')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-done-b').exists()).toBe(true))
    expect(byId(wrapper, 'compare-side-b-fields').attributes('style') ?? '').not.toContain('display: none')
  })
})
