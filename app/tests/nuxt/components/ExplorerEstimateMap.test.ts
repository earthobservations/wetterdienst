import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ExplorerEstimateMap from '../../../app/components/ExplorerEstimateMap.vue'

// The map of an interpolation's result in the Explorer (GH-5204), with the REST API stubbed: nothing is asked until it is opened, then one request for
// the stations of the time shown, one for each other time looked at, and none for a time looked at before.

let asked: { path: string, query: Record<string, string> }[]
let failing = false
let named = true
let updated: string | undefined
let gone = false
const remove: (() => void)[] = []
const mounted: { unmount: () => void }[] = []

const STATIONS = [
  { station_id: 'a', name: 'Alpha', latitude: 50.1, longitude: 8.9, elevation: 100 },
  { station_id: 'b', name: 'Beta', latitude: 49.95, longitude: 9.0, elevation: 200 },
  { station_id: 'c', name: 'Gamma', latitude: 49.95, longitude: 8.8, elevation: 300 },
]
const day = (n: number) => `2022-01-0${n}T00:00:00+00:00`

beforeEach(() => {
  asked = []
  failing = false
  named = true
  updated = undefined
  gone = false
  for (const path of ['/api/values', '/api/stations']) {
    remove.push(registerEndpoint(path, (event) => {
      const query = Object.fromEntries(new URL(event.node.req.url!, 'http://x').searchParams)
      asked.push({ path, query })
      if (failing) {
        setResponseStatus(event, 503, 'Service Unavailable')
        return { detail: 'busy' }
      }
      if (path === '/api/stations')
        return { stations: STATIONS }
      if (gone)
        return { metadata: { data_updated_at: null }, stations: [], values: [] }
      return { metadata: { data_updated_at: updated }, stations: named ? STATIONS : [], values: named ? STATIONS.map((s, i) => ({ station_id: s.station_id, timestamp: query.timestamp, value: i + 1 })) : [] }
    }))
  }
})
afterEach(() => {
  // a map left mounted would ask for its time after the test that chose it, into the next one's count
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  remove.splice(0).forEach(off => off())
})

const rows = [1, 2, 3].map(n => ({ station_id: '', resolution: 'daily', dataset: 'climate_summary', parameter: 'temperature_air_mean_2m', timestamp: day(n), value: n === 3 ? null : 2, taken_station_ids: n === 3 ? [] : ['a', 'b', 'c'] }))
const query = { provider: 'dwd', network: 'observation', latitude: 50, longitude: 8.9, humanize: true, convert_units: true }
const facts = [{ dataset: 'climate_summary', name: 'temperature_air_mean_2m', unit_symbol: '°C' }]

async function mount(props: Record<string, unknown> = {}) {
  const wrapper = await mountSuspended(ExplorerEstimateMap, { props: { mode: 'interpolation', query, rows, facts, ...props } as never })
  mounted.push(wrapper)
  const get = (testid: string) => wrapper.find(`[data-testid="${testid}"]`)
  return { wrapper, get }
}
async function settled(check: () => void) {
  await vi.waitFor(check, { timeout: 3000 })
  await flushPromises()
}

describe('the map of an estimate in the Explorer', () => {
  it('asks nothing until it is opened', async () => {
    const { get } = await mount()
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(asked).toEqual([])
    expect(get('estimate-map-toggle').attributes('aria-expanded')).toBe('false')
  })

  it('asks for the stations of the time shown, once for each time', async () => {
    const { get } = await mount()
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(get('estimate-map-table').exists()).toBe(true))
    expect(asked).toHaveLength(1)
    expect(asked[0]!.query).toMatchObject({ stations: 'a,b,c', timestamp: day(1) })
    const table = get('estimate-map-table').text()
    expect(table).toContain('Alpha')
    expect(table).toContain('1 °C')
    expect(table).toMatch(/\d+\s?%/)
    expect(get('estimate-map-value').text()).toBe('2 °C')

    await get('estimate-map-next').trigger('click')
    await settled(() => expect(asked).toHaveLength(2))
    expect(asked[1]!.query.timestamp).toBe(day(2))
    await get('estimate-map-previous').trigger('click')
    await settled(() => expect(get('estimate-map-time').text()).toContain('1 Jan 2022'))
    await new Promise(resolve => setTimeout(resolve, 500))
    expect(asked).toHaveLength(2)
  })

  it('says why a time has no value and shows the stations of the other times', async () => {
    named = false
    const { get } = await mount()
    await get('estimate-map-toggle').trigger('click')
    await get('estimate-map-slider').setValue('2')
    await settled(() => expect(get('estimate-map-notes').text()).toContain('none of the stations shown'))
    expect(get('estimate-map-value').text()).toBe('no value')
    // the readings named no station, so they are looked up by id
    expect(asked.at(-1)!.path).toBe('/api/stations')
    expect(get('estimate-map-table').text()).toContain('Alpha')
    expect(get('estimate-map-table').text()).toContain('not used')
  })

  it('says that the stations could not be loaded and asks again', async () => {
    failing = true
    const { wrapper, get } = await mount()
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(wrapper.find('[role="alert"]').exists()).toBe(true))
    failing = false
    await wrapper.find('[role="alert"] button').trigger('click')
    await settled(() => expect(get('estimate-map-table').exists()).toBe(true))
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('leaves nothing of the time before where the next one fails', async () => {
    const { wrapper, get } = await mount()
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(get('estimate-map-table').exists()).toBe(true))
    failing = true
    await get('estimate-map-next').trigger('click')
    await settled(() => expect(wrapper.find('[role="alert"]').exists()).toBe(true))
    expect(get('estimate-map-table').exists()).toBe(false)
    expect(wrapper.find('[role="status"]').text()).toBe('')
  })

  it('goes to the day typed or the last before it, and not to a year half typed', async () => {
    const monthly = [3, 4, 5].map(month => ({ ...rows[0]!, timestamp: `2022-0${month}-01T00:00:00+00:00` }))
    const { get } = await mount({ rows: monthly })
    await get('estimate-map-toggle').trigger('click')
    const field = get('estimate-map-day').element as HTMLInputElement
    async function type(day: string) {
      field.value = day
      field.dispatchEvent(new Event('change'))
      await flushPromises()
    }
    await type('2022-04-15')
    expect(get('estimate-map-time').text()).toContain('1 Apr 2022')
    await type('0002-05-01')
    expect(get('estimate-map-time').text()).toContain('1 Apr 2022')
    await type('2022-05-01')
    expect(get('estimate-map-time').text()).toContain('1 May 2022')
  })

  it('says where the readings of a forecast are of a newer run than the estimate', async () => {
    updated = '2022-01-01T12:00:00+00:00'
    const { get } = await mount({ query: { ...query, network: 'mosmix' }, updated: '2022-01-01T06:00:00+00:00' })
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(get('estimate-map-notes').text()).toContain('newer forecast run'))
  })

  it('says where a forecast no longer has the readings of the estimate', async () => {
    gone = true
    const { get } = await mount({ query: { ...query, network: 'mosmix' } })
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(get('estimate-map-notes').text()).toContain('may have replaced it'))
  })

  it('asks by the canonical name where the rows carry the source\'s own', async () => {
    const own = rows.map(row => ({ ...row, parameter: 'evaporation/last_24_hours' }))
    const { get } = await mount({ rows: own, query: { ...query, humanize: false }, facts: [{ dataset: 'climate_summary', name: 'evapotranspiration_last_24h', name_original: 'evaporation/last_24_hours' }] })
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(asked).toHaveLength(1))
    expect(asked[0]!.query.parameters).toBe('daily/climate_summary/evapotranspiration_last_24h')
  })

  it('does not write over the date field while it is typed in', async () => {
    const { get } = await mount()
    await get('estimate-map-toggle').trigger('click')
    const field = get('estimate-map-day').element as HTMLInputElement
    await get('estimate-map-day').trigger('focus')
    await get('estimate-map-next').trigger('click')
    expect(field.value).toBe('2022-01-01')
    await get('estimate-map-day').trigger('blur')
    expect(field.value).toBe('2022-01-02')
  })

  it('gives no reason where no time of the answer took a station', async () => {
    const { get } = await mount({ rows: [rows[2]!] })
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(get('estimate-map-notes').text()).toContain('for this parameter at any other time'))
    expect(get('estimate-map-notes').text()).not.toContain('surround')
    expect(asked).toEqual([])
  })

  it('shows the readings brought to the elevation beside those measured, and what was done', async () => {
    const made = { elevation: 800, elevation_corrected: ['daily/climate_summary/temperature_air_mean_2m'] }
    const { get, wrapper } = await mount({ made })
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(get('estimate-map-table').exists()).toBe(true))
    expect(get('estimate-map-table').text()).toContain('At 800\u00A0m')
    // Alpha reads 1 at 100 m: 700 m higher by 0.65 per 100 m
    expect(wrapper.findAll('[data-testid="estimate-map-brought"]').map(cell => cell.text())).toContain('-3.55 °C')
    expect(get('estimate-map-notes').text()).toContain('0.65 °C per 100 m')
  })

  it('has no such column or sentence for a quantity that is not corrected', async () => {
    const { get } = await mount({ made: { elevation: 800, elevation_corrected: [] } })
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(get('estimate-map-table').exists()).toBe(true))
    expect(get('estimate-map-table').text()).not.toContain('At 800\u00A0m')
    expect(get('estimate-map').text()).not.toContain('brought')
  })

  it('writes an hour with its zone for values finer than daily', async () => {
    const hourly = rows.map(row => ({ ...row, resolution: 'hourly', timestamp: row.timestamp.replace('T00', 'T04') }))
    const { get } = await mount({ rows: hourly })
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(get('estimate-map-time').text()).toBe('1 Jan 2022, 04:00 UTC'))
    expect(get('estimate-map-slider').attributes('aria-valuetext')).toBe('1 Jan 2022, 04:00 UTC')
  })

  it('forgets what it fetched when the answer changes', async () => {
    const { wrapper, get } = await mount()
    await get('estimate-map-toggle').trigger('click')
    await settled(() => expect(asked).toHaveLength(1))
    await wrapper.setProps({ query: { ...query, latitude: 50.01 } })
    await settled(() => expect(asked).toHaveLength(2))
    await new Promise(resolve => setTimeout(resolve, 500))
    expect(asked).toHaveLength(2)
  })
})
