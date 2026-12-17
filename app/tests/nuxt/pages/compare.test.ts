import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery, setResponseStatus } from 'h3'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtData, useRouter } from '#imports'
import ComparePage from '~/pages/compare.vue'
import { COMPARE_MEASURES } from '~/utils/compare-measures'
import { overlapOf, rollUpAll } from '~/utils/compare-rollup'
import { recordsOfAnswer } from '~/utils/compare-source'
import { compareStationsAnswer, statisticsAnswer } from '../../helpers/compare-answer'
import { providersAnswer } from '../fixtures/providers'

// The comparison of two stations (GH-4826), through the page: the link, the request, the table, the honesty block, the states of a short record, a station that
// did not arrive, a failure, and what the page writes back to the address.

const asked: Array<Record<string, string>> = []
let respond: (query: Record<string, string>) => unknown = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp! })
let status = 200
let stationsStatus = 200
registerEndpoint('/api/statistics', (event) => {
  const query = getQuery(event) as Record<string, string>
  asked.push(query)
  if (status !== 200)
    setResponseStatus(event, status)
  return status === 200 ? respond(query) : { detail: 'The backend is down' }
})
registerEndpoint('/api/stations', (event) => {
  if (stationsStatus !== 200)
    setResponseStatus(event, stationsStatus)
  return stationsStatus === 200 ? compareStationsAnswer() : { detail: 'no list' }
})
registerEndpoint('/api/providers', () => providersAnswer())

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

const MUNICH_HAMBURG = '?side=dwd/observation/03379&side=dwd/observation/01975'

afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  asked.length = 0
  respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp! })
  status = 200
  stationsStatus = 200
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
    // a station named twice is one side
    await vi.waitFor(() => expect(byId(wrapper, 'compare-empty').exists()).toBe(true))
    expect(asked).toEqual([])
  })

  it('says that a station of the link has no monthly values, beside its side', async () => {
    const wrapper = await mountCompare('?side=dwd/observation/99999&side=dwd/observation/01975')
    await vi.waitFor(() => expect(byId(wrapper, 'compare-unknown-a').exists()).toBe(true))
    expect(byId(wrapper, 'compare-unknown-a').text()).toBe('Station 99999 has no monthly values of DWD\'s observations, so it cannot be compared here.')
    expect(asked).toEqual([])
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

  it('writes a row for each of the seven measures with the figures of A, B and A - B, made by the roll-up', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    const records = recordsOfAnswer(statisticsAnswer(['03379', '01975'], { timestamp: '1991/2020' }), ['03379', '01975'])
    const rollups = rollUpAll(records.months.get('03379')!, records.months.get('01975')!, { from: 1991, to: 2020 })
    expect(overlapOf(rollups, { from: 1991, to: 2020 }).shared).toBe(30)
    const rows = wrapper.findAll('[data-testid="compare-table"] tbody tr')
    expect(rows).toHaveLength(COMPARE_MEASURES.length)
    const temperature = rollups[0]!
    const cells = rows[0]!.findAll('td').map(cell => cell.text())
    expect(cells[0]).toBe(temperature.year.a!.toFixed(1))
    expect(cells[1]).toBe(temperature.year.b!.toFixed(1))
    expect(cells[2]!.replace('\u00A0', ' ')).toContain(`${temperature.year.difference! > 0 ? '+' : ''}${temperature.year.difference!.toFixed(1)} K`)
    // the sign is spelled out for a screen reader
    expect(rows[0]!.find('td.font-medium .sr-only').text()).toMatch(/^A is \d\.\d K (higher|lower) than B$/)
    expect(rows[0]!.find('th').text()).toContain('Air temperature, mean of the year')
  })

  it('draws a chart of the twelve months for each measure, with its values in a table behind it', async () => {
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await shown(wrapper)
    expect(wrapper.findAll('[data-testid="compare-chart-svg"]')).toHaveLength(7)
    expect(wrapper.find('[data-testid="compare-chart-svg"]').attributes('role')).toBe('img')
    expect(wrapper.find('[data-testid="compare-chart-svg"]').attributes('aria-label')).toContain('Air temperature, mean of the year, °C: twelve months, A and B.')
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

  it('says which station did not arrive, with Retry, where the second asking is cut short too', async () => {
    respond = query => statisticsAnswer(query.stations!.split(','), { timestamp: query.timestamp!, unread: ['03379'] })
    const wrapper = await mountCompare(MUNICH_HAMBURG)
    await vi.waitFor(() => expect(byId(wrapper, 'compare-partial').exists()).toBe(true))
    expect(byId(wrapper, 'compare-partial').text()).toContain('DWD took too long for A (München-Stadt). Try again.')
    // no difference until both are in
    expect(byId(wrapper, 'compare-table').exists()).toBe(false)
    expect(byId(wrapper, 'compare-honesty').exists()).toBe(false)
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

  it('tells that the list of stations could not be loaded, with Retry', async () => {
    stationsStatus = 500
    const wrapper = await mountCompare()
    await vi.waitFor(() => expect(byId(wrapper, 'compare-stations-failed').exists()).toBe(true))
    expect(byId(wrapper, 'compare-stations-failed').text()).toContain('The stations with monthly values could not be loaded.')
  })
})

describe('the years', () => {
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
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/03379', 'dwd/observation/01975']))
    await byId(wrapper, 'compare-swap').trigger('click')
    await vi.waitFor(() => expect(queryOfRoute().side).toEqual(['dwd/observation/01975', 'dwd/observation/03379']))
    // the letters follow: Hamburg is A now, and the statistics of the pair are the ones kept for the visit
    await vi.waitFor(() => expect(byId(wrapper, 'compare-honesty').text()).toContain('A: Hamburg-Fuhlsbüttel (station 01975)'))
    expect(asked).toHaveLength(1)
  })

  it('writes the table view, which shows the months as tables in place of the charts, and reads it back', async () => {
    const wrapper = await mountCompare(`${MUNICH_HAMBURG}&view=table`)
    await shown(wrapper)
    expect(wrapper.findAll('[data-testid="compare-chart-svg"]')).toHaveLength(0)
    expect(wrapper.findAll('[data-testid^="compare-months-"]')).toHaveLength(7)
    expect(byId(wrapper, 'compare-months-precipitation').find('table caption').text()).toBe('Precipitation, total of the year, mm: the months of the year, mean over the years both have')
    expect(byId(wrapper, 'compare-months-precipitation').findAll('tbody tr')).toHaveLength(12)
    expect(queryOfRoute().view).toBe('table')
    await wrapper.find('[data-testid="compare-view"] [role="radio"]').trigger('click')
    await vi.waitFor(() => expect(queryOfRoute().view).toBeUndefined())
    expect(wrapper.findAll('[data-testid="compare-chart-svg"]')).toHaveLength(7)
  })
})
