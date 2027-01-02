import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { getQuery, setResponseStatus } from 'h3'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtData, clearNuxtState, useRouter } from '#imports'
import ClimateTool from '~/components/ClimateTool.vue'
import SegmentedControl from '~/components/SegmentedControl.vue'
import StationPicker from '~/components/StationPicker.vue'
import { climateStatisticsAnswer } from '../../helpers/climate-answer'

// The climate of a place (GH-4791), through its component: the link, the failures and their Retry, the station that is not there, and what is said of a record
// that is too short, empty or very wet.

const station = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.6, longitude: 10, start_timestamp: '1936-01-01T00:00:00+00:00', end_timestamp: '2026-12-31T00:00:00+00:00' }
const closed = { ...station, station_id: '00001', name: 'Closed', end_timestamp: '2001-12-31T00:00:00+00:00' }

let listStatus = 200
let skipped = false
let held: Promise<void> | null = null
let byIdStatus = 200
let statisticsStatus = 200
let asked: Array<Record<string, string>> = []
let years: [number, number] = [1961, 2025]
let change: (answer: ReturnType<typeof climateStatisticsAnswer>, query: Record<string, string>) => void = () => {}

registerEndpoint('/api/stations', async (event) => {
  const query = getQuery(event) as Record<string, string>
  if (query.stations)
    await held
  const status = query.stations ? byIdStatus : listStatus
  if (status !== 200) {
    setResponseStatus(event, status)
    return { detail: 'The backend is down' }
  }
  const stations = query.stations ? [station, closed].filter(one => one.station_id === query.stations) : [station]
  return skipped ? { stations: query.stations ? [] : stations, metadata: { warnings: [{ code: 'file-skipped', message: 'DWD did not deliver a directory.' }] } } : { stations }
})
registerEndpoint('/api/statistics', (event) => {
  const query = getQuery(event) as Record<string, string>
  asked.push(query)
  if (statisticsStatus !== 200) {
    setResponseStatus(event, statisticsStatus)
    return { detail: 'The backend is down' }
  }
  const answer = climateStatisticsAnswer(query, years)
  change(answer, query)
  return answer
})

const mounted: Array<{ unmount: () => void }> = []
async function mountAt(path: string) {
  const wrapper = await mountSuspended(ClimateTool, { route: path, attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}
const result = (wrapper: Awaited<ReturnType<typeof mountAt>>) => wrapper.find('[data-testid="climate-result"]')

afterEach(async () => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  clearNuxtData()
  clearNuxtState()
  await useRouter().replace('/')
  listStatus = byIdStatus = statisticsStatus = 200
  skipped = false
  held = null
  asked = []
  years = [1961, 2025]
  change = () => {}
})

describe('the climate of a place', () => {
  it('reads the station of a link with two requests, and draws it on the usual scale', async () => {
    const wrapper = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(result(wrapper).find('svg[role="img"]').exists()).toBe(true))
    expect(asked).toHaveLength(2)
    expect(wrapper.find('[data-testid="climate-scale"]').text()).toContain('10 °C is level with 20 mm')
    expect(wrapper.find('a[href^="/stripes"]').exists()).toBe(true)
  })

  it('keeps the station where the source that is chosen is pressed again', async () => {
    const wrapper = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(result(wrapper).exists()).toBe(true))
    wrapper.findComponent(SegmentedControl).vm.$emit('update:modelValue', 'dwd')
    await flushPromises()
    expect(wrapper.text()).toContain('Hamburg-Fuhlsbüttel')
    expect(result(wrapper).exists()).toBe(true)
  })

  it('says that statistics failed, and asks again on Retry', async () => {
    statisticsStatus = 502
    const wrapper = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(wrapper.find('[role="alert"]').exists()).toBe(true))
    statisticsStatus = 200
    await wrapper.findAll('button').find(button => button.text() === 'Retry')!.trigger('click')
    await vi.waitFor(() => expect(result(wrapper).exists()).toBe(true))
  })

  it('offers a Retry where the list of stations could not be read', async () => {
    listStatus = 502
    const wrapper = await mountAt('/climate')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="station-list-failed"]').exists()).toBe(true))
    listStatus = 200
    await wrapper.find('[data-testid="station-list-retry"]').trigger('click')
    await vi.waitFor(() => expect((wrapper.findComponent(StationPicker).props() as { stations: unknown[] }).stations).toHaveLength(1))
  })

  it('says that a linked station could not be read, with a Retry, and that one there is none of is none', async () => {
    byIdStatus = 502
    const wrapper = await mountAt('/climate?station=00001')
    const failure = () => wrapper.find('[data-testid="climate-linked-failure"]')
    await vi.waitFor(() => expect(failure().exists()).toBe(true))
    expect(failure().text()).toContain('00001')
    byIdStatus = 200
    await failure().find('button').trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Closed'))
    // a station of DWD that no longer reports has no climate stripes
    await vi.waitFor(() => expect(result(wrapper).exists()).toBe(true))
    expect(wrapper.find('a[href^="/stripes"]').exists()).toBe(false)

    mounted.splice(0).forEach(one => one.unmount())
    clearNuxtData()
    const unknown = await mountAt('/climate?station=99999')
    await vi.waitFor(() => expect(unknown.find('[data-testid="climate-linked-failure"]').text()).toContain('There is no station 99999'))
    expect(unknown.find('[data-testid="climate-linked-failure"] button').exists()).toBe(false)
  })

  it('says why there is no normal where the record is too short', async () => {
    years = [2000, 2020]
    const wrapper = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(result(wrapper).exists()).toBe(true))
    expect(result(wrapper).text()).toContain('24')
    expect(result(wrapper).text()).toContain('21')
    expect(result(wrapper).find('svg[role="img"]').exists()).toBe(false)
  })

  it('says that a station has nothing to show', async () => {
    change = answer => answer.series!.forEach(series => series.groups = [])
    const wrapper = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(result(wrapper).exists()).toBe(true))
    expect(result(wrapper).find('h2').exists()).toBe(false)
    expect(result(wrapper).find('[role="status"]').exists()).toBe(true)
  })

  it('takes another scale for very much rain and says so, and has no rain in the legend of a station without', async () => {
    change = answer => answer.series!.forEach(series => series.groups?.forEach((group: any) => {
      if ('sum' in group)
        group.sum *= 20
    }))
    const wrapper = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="climate-scale"]').exists()).toBe(true))
    expect(wrapper.find('[data-testid="climate-scale"]').text()).toContain('not the usual')

    mounted.splice(0).forEach(one => one.unmount())
    clearNuxtData()
    change = (answer) => {
      answer.series = answer.series!.filter(series => series.parameter !== 'precipitation_amount')
    }
    const dry = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(result(dry).find('figcaption').exists()).toBe(true))
    expect(result(dry).find('figcaption').text()).not.toContain('Precipitation')
  })

  it('takes a skipped file for an outage with a Retry, and never for a station that is not there or a short record', async () => {
    skipped = true
    years = [2015, 2020]
    change = answer => Object.assign(answer.metadata!, { warnings: [{ code: 'file-skipped', message: 'DWD did not deliver a file.' }] })
    const wrapper = await mountAt('/climate?station=00001')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="climate-linked-failure"]').exists()).toBe(true))
    expect(wrapper.find('[data-testid="climate-linked-failure"]').text()).not.toContain('There is no station')
    expect(wrapper.find('[data-testid="climate-linked-failure"] button').exists()).toBe(true)
    expect(wrapper.find('[data-testid="climate-list-partial"]').exists()).toBe(true)

    mounted.splice(0).forEach(one => one.unmount())
    clearNuxtData()
    skipped = false
    const short = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(short.find('[data-testid="climate-partial"]').exists()).toBe(true))
    expect(result(short).text()).not.toContain('complete years')
    change = () => {}
    years = [1961, 2025]
    await short.find('[data-testid="climate-partial"] button').trigger('click')
    await vi.waitFor(() => expect(short.find('[data-testid="climate-partial"]').exists()).toBe(false))
    expect(result(short).find('svg[role="img"]').exists()).toBe(true)
  })

  it('keeps the focus on the Retry that fails again, and hands it to the result that one brings', async () => {
    statisticsStatus = 502
    const wrapper = await mountAt('/climate?station=01975')
    const button = () => wrapper.find('[role="alert"] ~ button')
    await vi.waitFor(() => expect(button().exists()).toBe(true))
    ;(button().element as HTMLElement).focus()
    const before = asked.length
    await button().trigger('click')
    await vi.waitFor(() => expect(asked.length).toBe(before + 1))
    await vi.waitFor(() => expect(button().attributes('aria-busy')).toBeUndefined())
    expect(document.activeElement).toBe(button().element)
    statisticsStatus = 200
    await button().trigger('click')
    await vi.waitFor(() => expect(document.activeElement).toBe(result(wrapper).element))
  })

  it('leaves the picker the reader is in open when a linked station arrives', async () => {
    let release!: () => void
    held = new Promise<void>(resolve => release = resolve)
    const wrapper = await mountAt('/climate?station=00001')
    await vi.waitFor(() => expect(wrapper.find('[role="status"]').exists()).toBe(true))
    await wrapper.findComponent(SegmentedControl).trigger('focusin')
    release()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Closed'))
    expect(wrapper.find('button[aria-expanded="true"]').exists()).toBe(true)
  })

  it('takes nothing of a read that the reader has moved on from', async () => {
    const wrapper = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(result(wrapper).exists()).toBe(true))
    wrapper.findComponent(SegmentedControl).vm.$emit('update:modelValue', 'ghcn')
    await flushPromises()
    expect(result(wrapper).exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Hamburg-Fuhlsbüttel (')
  })

  it('names the service of the source in an outage, and keeps a partial result where its Retry fails', async () => {
    registerEndpoint('/_ghcn/stations', () => ({ stations: [{ ...station, station_id: 'USW00094728', name: 'New York' }] }))
    change = answer => Object.assign(answer.metadata!, { warnings: [{ code: 'file-skipped', message: 'A file was not delivered.' }] })
    const wrapper = await mountAt('/climate?provider=noaa&network=ghcn&station=USW00094728')
    const notice = () => wrapper.find('[data-testid="climate-partial"]')
    await vi.waitFor(() => expect(notice().exists()).toBe(true))
    expect(notice().text()).toContain('NOAA')
    expect(notice().text()).not.toContain('DWD')
    statisticsStatus = 502
    await notice().find('button').trigger('click')
    await vi.waitFor(() => expect(notice().find('[role="alert"]').exists()).toBe(true))
    expect(result(wrapper).find('svg[role="img"]').exists()).toBe(true)
  })

  it('tells the tour of a partial answer as a failure, and asks again for it', async () => {
    change = answer => Object.assign(answer.metadata!, { warnings: [{ code: 'file-skipped', message: 'A file was not delivered.' }] })
    const wrapper = await mountAt('/climate?station=01975')
    const status = () => (wrapper.vm as any).tourStatus
    await vi.waitFor(() => expect(status().chart.failure).toContain('DWD'))
    expect(status().chart.drawn).toBe(false)
    change = () => {}
    expect((wrapper.vm as any).tourRetry()).toBe(true)
    await vi.waitFor(() => expect(status().chart).toEqual({ drawn: true, failure: null }))
  })

  it('asks for the threshold days only when they are shown, and the chart once', async () => {
    const wrapper = await mountAt('/climate?station=01975&view=days')
    const days = () => wrapper.find('[data-testid="climate-days-result"]')
    await vi.waitFor(() => expect(days().find('[role="slider"]').exists()).toBe(true))
    expect(asked.map(query => query.aggregate)).toEqual(['count', 'count', 'count', 'count'])
    expect(days().findAll('[role="slider"]')).toHaveLength(5)
    const views = () => wrapper.findAllComponents(SegmentedControl).at(-1)!
    views().vm.$emit('update:modelValue', 'chart')
    await vi.waitFor(() => expect(result(wrapper).find('svg[role="img"]').exists()).toBe(true))
    expect(asked).toHaveLength(6)
    views().vm.$emit('update:modelValue', 'days')
    await flushPromises()
    expect(asked).toHaveLength(6)
    await vi.waitFor(() => expect(useRouter().currentRoute.value.query.view).toBe('days'))
  })

  it('says "at least" for a year with missing days, read with the keys, and keeps it out of the average', async () => {
    years = [1991, 2020]
    change = (answer, query) => {
      if (query.aggregate === 'count')
        answer.series!.forEach(series => Object.assign((series.groups as unknown as object[]).at(-1)!, { count: 3, searched: 200, complete: false }))
    }
    const wrapper = await mountAt('/climate?station=01975&view=days')
    await vi.waitFor(() => expect(wrapper.find('[role="slider"]').exists()).toBe(true))
    const slider = wrapper.find('[role="slider"]')
    await slider.trigger('keydown', { key: 'End' })
    expect(slider.attributes('aria-valuetext')).toBe('2020: at least 3 days (200 of 365 days measured)')
    expect(wrapper.find('[data-testid="climate-year-readout"]').text()).toBe('2020: at least 3 days (200 of 365 days measured)')
    await slider.trigger('keydown', { key: 'ArrowLeft' })
    expect(slider.attributes('aria-valuetext')).toMatch(/^2019: \d+ days$/)
    expect(wrapper.text()).toContain('they are left out of averages: 2020')
    expect(wrapper.find('[data-testid="climate-southern"]').exists()).toBe(false)
  })

  it('says of a station without temperatures that there is nothing to count', async () => {
    change = (answer) => {
      answer.series!.forEach(series => series.groups = [])
    }
    const wrapper = await mountAt('/climate?station=01975&view=days')
    await vi.waitFor(() => expect(wrapper.text()).toContain('no daily maximum or minimum temperature'))
  })

  it('asks a view that failed again when it is shown again', async () => {
    statisticsStatus = 502
    const wrapper = await mountAt('/climate?station=01975')
    await vi.waitFor(() => expect(wrapper.find('[role="alert"]').exists()).toBe(true))
    const views = () => wrapper.findAllComponents(SegmentedControl).at(-1)!
    views().vm.$emit('update:modelValue', 'days')
    await flushPromises()
    statisticsStatus = 200
    views().vm.$emit('update:modelValue', 'chart')
    await vi.waitFor(() => expect(result(wrapper).find('svg[role="img"]').exists()).toBe(true))
  })

  it('says a threshold no day has passed in a sentence, and the way to a year\'s number once above the charts', async () => {
    years = [1991, 2020]
    change = (answer, query) => {
      if (query.filter === 'value>=30')
        answer.series!.forEach(series => (series.groups as unknown as Array<{ count: number }>).forEach(group => group.count = 0))
      if (query.filter === 'value>=20')
        answer.series!.forEach(series => (series.groups as unknown as Array<object>).forEach((group, index) => Object.assign(group, { count: 0, complete: index > 0 })))
    }
    const wrapper = await mountAt('/climate?station=01975&view=days')
    await vi.waitFor(() => expect(wrapper.findAll('[role="slider"]')).toHaveLength(3))
    expect(wrapper.text()).toContain('No hot day in the 30 years of the record')
    expect(wrapper.text()).toContain('No tropical night in the days measured in the 30 years of the record')
    const slider = wrapper.find('[role="slider"]')
    expect(wrapper.find(`#${slider.attributes('aria-describedby')}`).text()).toContain('Tap a bar')
    expect(wrapper.find('[data-testid="climate-year-readout"]').text()).toBe('')
    expect(wrapper.text().match(/Tap a bar/g)).toHaveLength(4)
  })

  it('does not call the year still running a gap, and explains no bars where none are drawn', async () => {
    const thisYear = new Date().getUTCFullYear()
    years = [thisYear - 2, thisYear]
    change = (answer) => {
      answer.series!.forEach(series => (series.groups as unknown as Array<{ year: number }>).forEach(group => Object.assign(group, { count: 0, complete: group.year < thisYear })))
    }
    const wrapper = await mountAt('/climate?station=01975&view=days')
    await vi.waitFor(() => expect(wrapper.text()).toContain('No frost day in the 3 years of the record'))
    expect(wrapper.find('[role="slider"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('One bar per year')
    expect(wrapper.text()).not.toContain('Tap a bar')
    expect(wrapper.text()).not.toContain('Years with missing days')
  })

  it('ranks the records from the months of the chart, and says what is not ranked', async () => {
    years = [1991, 2020]
    change = (answer, query) => {
      // one warm year, and a month of it that the station did not read in another
      for (const series of answer.series!) {
        for (const group of series.groups as unknown as Array<{ year: number, month: number, mean?: number, complete: boolean }>) {
          if (query.aggregate === 'mean' && group.year === 2000)
            group.mean = group.mean! + 2
          if (query.aggregate === 'mean' && group.year === 1995 && group.month === 3)
            group.complete = false
        }
      }
    }
    const wrapper = await mountAt('/climate?station=01975&view=records')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="climate-records-warmestYears"]').exists()).toBe(true))
    expect(asked).toHaveLength(2)
    const text = wrapper.text()
    expect(text).toContain('Records of the station, 1991 to 2020')
    expect(text).toContain('measured and complete months')
    const warmest = wrapper.find('[data-testid="climate-records-warmestYears"] tbody tr').findAll('td, th').map(cell => cell.text())
    expect(warmest.slice(0, 2)).toEqual(['1', '2000'])
    // 2 °C over every other year, of which the average is made with it: 30 years, one of them without a March
    expect(warmest[3]).toBe('+1.9 °C')
    // 29 years that read the same share a rank, and have one difference
    const coldest = wrapper.findAll('[data-testid="climate-records-coldestYears"] tbody tr')
    expect(new Set(coldest.map(row => row.findAll('td')[0]!.text()))).toEqual(new Set(['1']))
    expect(new Set(coldest.map(row => row.findAll('td')[2]!.text())).size).toBe(1)
    expect(wrapper.find('[data-testid="climate-left-out"]').text()).toContain('Temperature: 1 year (1995)')
    expect(wrapper.find('[data-testid="climate-left-out"]').text()).toContain('Temperature: 1 month')
  })

  it('says of a series whose every month lacks days that it is not ranked', async () => {
    years = [1991, 2020]
    change = (answer, query) => {
      if (query.aggregate === 'sum')
        answer.series!.forEach(series => (series.groups as unknown as Array<{ complete: boolean }>).forEach(group => group.complete = false))
    }
    const wrapper = await mountAt('/climate?station=01975&view=records')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="climate-left-out"]').exists()).toBe(true))
    expect(wrapper.find('[data-testid="climate-records-wettestYears"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="climate-left-out"]').text()).toContain('Precipitation: 30 years')
  })

  it('says the years of each quantity where they differ', async () => {
    years = [1991, 2020]
    change = (answer, query) => {
      if (query.aggregate === 'mean')
        answer.series!.forEach(series => Object.assign(series, { groups: (series.groups as unknown as Array<{ year: number }>).filter(group => group.year >= 2000) }))
    }
    const wrapper = await mountAt('/climate?station=01975&view=records')
    await vi.waitFor(() => expect(wrapper.find('[data-testid="climate-records-spans"]').exists()).toBe(true))
    expect(wrapper.find('[data-testid="climate-records-spans"]').text()).toBe('Temperature: 2000–2020 · Precipitation: 1991–2020')
  })
})
