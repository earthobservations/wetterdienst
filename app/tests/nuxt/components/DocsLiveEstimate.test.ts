import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { setResponseHeader, setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import DocsLiveEstimate from '../../../app/components/DocsLiveEstimate.vue'

// The live example of interpolation and summary (GH-5175), with the REST API stubbed: it opens with the recorded answer and asks nothing, and asks
// with two requests once the reader changes something. A gate holds an answer where the order of answers matters.

// `registerEndpoint` is the backend; it is blind to a request's signal, so what is given up is told by what the page shows and asks
interface Call { path: string, query: Record<string, string>, answer: (body: unknown) => void, fail: () => void }

let calls: Call[]
const remove: (() => void)[] = []

beforeEach(() => {
  calls = []
  for (const path of ['/api/interpolate', '/api/summarize', '/api/values']) {
    remove.push(registerEndpoint(path, event => new Promise((resolve) => {
      const query = Object.fromEntries(new URL(event.node.req.url!, 'http://x').searchParams)
      calls.push({
        path,
        query,
        answer: resolve,
        fail: () => {
          setResponseStatus(event, 503, 'Service Unavailable')
          setResponseHeader(event, 'retry-after', 60)
          resolve({ detail: 'The server is busy.' })
        },
      })
    })))
  }
})
afterEach(() => remove.splice(0).forEach(off => off()))

/** Wait until the page has asked `count` requests */
const asked = (count: number) => vi.waitFor(() => expect(calls.length).toBeGreaterThanOrEqual(count))
/** Wait until an answer is on the page */
async function settled(check: () => void) {
  await vi.waitFor(check)
  await flushPromises()
}

const station = (id: string, name: string, latitude: number, longitude: number, distance: number) => ({ station_id: id, name, latitude, longitude, elevation: 100, distance })
const STATIONS = [station('1', 'Alpha', 50.1, 8.9, 11), station('2', 'Beta', 49.95, 9.0, 12), station('3', 'Gamma', 49.95, 8.8, 13), station('4', 'Delta', 50.3, 9.4, 40)]

function estimate(value: number | null, ids = ['1', '2', '3', '4']) {
  return {
    metadata: { provider: { attribution: 'Source: Stub', license: null }, processing_note: 'Processed.', parameters: [{ unit_symbol: '°C' }], warnings: [{ message: 'No station near.' }] },
    stations: value === null ? [] : STATIONS,
    values: [{ timestamp: '2022-01-01T00:00:00+00:00', value, taken_station_ids: value === null ? [] : ids }],
  }
}
const readings = { stations: STATIONS, values: STATIONS.map(s => ({ station_id: s.station_id, timestamp: '2022-01-01T00:00:00+00:00', value: 3 })) }

async function mount(mode = 'interpolation') {
  const wrapper = await mountSuspended(DocsLiveEstimate, { props: { mode } })
  const get = (testid: string) => wrapper.find(`[data-testid="${testid}"]`)
  async function change(label: string, value: string) {
    const input = wrapper.findAll('label').find(l => l.text().startsWith(label))!.find('input, select')
    await input.setValue(value)
  }
  const submit = async () => {
    await wrapper.find('form').trigger('submit')
    await flushPromises()
  }
  const radio = async (name: string) => {
    await wrapper.findAll('[role="radio"]').find(r => r.text() === name)!.trigger('click')
    await flushPromises()
  }
  return { wrapper, get, change, submit, radio }
}

/** Answer the two requests of an interpolation that start at `from` */
async function answer(value: number, from = calls.length - 1) {
  const count = calls.length
  calls[from]!.answer(estimate(value))
  await asked(count + 1)
  calls.at(-1)!.answer(readings)
}

describe('the live example of the documentation', () => {
  it('opens with the recorded answer and asks nothing, also when the reader switches to the other example', async () => {
    const { get, radio, wrapper } = await mount()
    expect(get('live-estimate-value').text()).toBe('10.0 °C')
    expect(get('live-estimate-status').text()).toContain('Recorded example. Interpolation')
    expect(get('live-estimate-credit').text()).toContain('Deutscher Wetterdienst')
    await radio('Summary')
    expect(get('live-estimate-status').text()).toContain('1 Feb 2009 to 28 Feb 2009')
    expect(wrapper.findAll('tbody tr')).toHaveLength(6)
    expect(calls).toHaveLength(0)
  })

  it('opens with the summary where the page says so', async () => {
    const { get } = await mount('summary')
    expect(get('live-estimate-status').text()).toContain('Summary of daily mean air temperature')
    expect(get('live-estimate-date').text()).toBe('10 Feb 2009')
  })

  it('asks nothing per keystroke, and two requests for one change', async () => {
    const { change, submit, get } = await mount()
    await change('Latitude', '5')
    await change('Latitude', '50.05')
    expect(calls).toHaveLength(0)
    await submit()
    await asked(1)
    expect(calls.map(c => c.path)).toEqual(['/api/interpolate'])
    expect(calls[0]!.query.latitude).toBe('50.05')
    expect(get('live-estimate-status').text()).toContain('Asking the API …')
    // the answer before stays while the new one is on its way
    expect(get('live-estimate-value').text()).toBe('10.0 °C')
    await answer(7)
    await settled(() => expect(get('live-estimate-value').text()).toBe('7.0 °C'))
    expect(calls.map(c => c.path)).toEqual(['/api/interpolate', '/api/values'])
    expect(calls[1]!.query.stations).toBe('1,2,3,4')
    expect(get('live-estimate-value').text()).toBe('7.0 °C')
    expect(get('live-estimate-status').text()).toContain('at 50.05° N')
    expect(get('live-estimate-status').text()).not.toContain('Recorded')
  })

  it('asks a summary and the nearest stations beside it', async () => {
    const { submit, radio } = await mount()
    await submit()
    await asked(1)
    await answer(5)
    await settled(() => expect(calls).toHaveLength(2))
    calls.length = 0
    await radio('Summary')
    await asked(2)
    expect(calls.map(c => c.path)).toEqual(['/api/summarize', '/api/values'])
    expect(calls[1]!.query.rank).toBe('5')
  })

  it('says that a request failed, keeps the answer before, and asks the same again on Retry', async () => {
    const { change, submit, get, wrapper } = await mount()
    await change('Longitude', '9')
    await submit()
    await asked(1)
    calls[0]!.fail()
    await settled(() => expect(get('live-estimate-error').exists()).toBe(true))
    expect(get('live-estimate-error').text()).toContain('The request failed (503): The server is busy.')
    expect(get('live-estimate-value').text()).toBe('10.0 °C')
    await wrapper.findAll('button').find(b => b.text() === 'Retry')!.trigger('click')
    await asked(2)
    expect(calls[1]!.query.longitude).toBe('9')
    await answer(4)
    await settled(() => expect(get('live-estimate-value').text()).toBe('4.0 °C'))
    expect(get('live-estimate-error').exists()).toBe(false)
    expect(get('live-estimate-value').text()).toBe('4.0 °C')
  })

  it('gives up a request that was overtaken, whose late answer changes nothing', async () => {
    const { change, submit, get } = await mount()
    await change('Latitude', '50.1')
    await submit()
    await asked(1)
    await change('Latitude', '50.2')
    await submit()
    await asked(2)
    await answer(2, 1)
    await settled(() => expect(get('live-estimate-value').text()).toBe('2.0 °C'))
    calls[0]!.answer(estimate(99))
    await new Promise(resolve => setTimeout(resolve, 50))
    await flushPromises()
    expect(get('live-estimate-value').text()).toBe('2.0 °C')
    expect(get('live-estimate-status').text()).toContain('50.2° N')
    // and no readings were asked for the one given up
    expect(calls.map(c => c.path)).toEqual(['/api/interpolate', '/api/interpolate', '/api/values'])
  })

  it('says why the boxes name no request, and asks nothing', async () => {
    const { change, submit, get } = await mount()
    await change('Last day', '2022-03-31')
    await submit()
    expect(get('live-estimate-invalid').text()).toContain('at most 31 days')
    expect(calls).toHaveLength(0)
  })

  it('gives station pressure a height, and takes it back for precipitation', async () => {
    const { change } = await mount()
    await change('Quantity', 'pressure_air_site_mean')
    await asked(1)
    expect(calls[0]!.query.elevation).toBe('120')
    await change('Quantity', 'precipitation_amount')
    await asked(2)
    expect(calls[1]!.query).not.toHaveProperty('elevation')
  })

  it('says that the API gave no value, with what it says of it', async () => {
    const { submit, get } = await mount()
    await submit()
    await asked(1)
    calls[0]!.answer(estimate(null))
    await asked(2)
    expect(calls[1]!.query).toMatchObject({ distance: '40' })
    calls[1]!.answer({ stations: [], values: [] })
    await settled(() => expect(get('live-estimate-empty').exists()).toBe(true))
    expect(get('live-estimate-empty').text()).toContain('No station near.')
    expect(get('live-estimate-table').exists()).toBe(false)
  })

  it('keeps what was typed when the estimate is switched before Update, and says Recorded only of the recorded', async () => {
    const { change, radio, get } = await mount()
    await change('Latitude', '52.5')
    await radio('Summary')
    await asked(2)
    expect(calls.map(c => c.path)).toEqual(['/api/summarize', '/api/values'])
    expect(calls[0]!.query.latitude).toBe('52.5')
    calls[0]!.answer(estimate(5))
    calls[1]!.answer(readings)
    await settled(() => expect(get('live-estimate-status').text()).toContain('52.5° N'))
    expect(get('live-estimate-status').text()).not.toContain('Recorded')
  })

  it('asks nothing for a press of the choice already made', async () => {
    const { submit, radio } = await mount()
    await submit()
    await asked(1)
    await radio('Interpolation')
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(calls).toHaveLength(1)
  })

  it('keeps a height typed over the one it filled in', async () => {
    const { change } = await mount()
    await change('Quantity', 'pressure_air_site_mean')
    await asked(1)
    await change('Height', '800')
    await change('Quantity', 'temperature_air_mean_2m')
    await asked(2)
    expect(calls[1]!.query.elevation).toBe('800')
  })

  it('keeps the message and its Retry until the retry is answered', async () => {
    const { submit, get, wrapper } = await mount()
    await submit()
    await asked(1)
    calls[0]!.fail()
    await settled(() => expect(get('live-estimate-error').exists()).toBe(true))
    expect(get('live-estimate-status').text()).toContain('Recorded example.')
    await wrapper.findAll('button').find(b => b.text() === 'Retry')!.trigger('click')
    await asked(2)
    expect(get('live-estimate-error').exists()).toBe(true)
    await answer(4)
    await settled(() => expect(get('live-estimate-error').exists()).toBe(false))
  })

  it('asks for the readings of a station a summary took beyond the nearest', async () => {
    const { submit } = await mount('summary')
    await submit()
    await asked(2)
    const summary = estimate(5)
    calls.find(c => c.path === '/api/summarize')!.answer({ ...summary, values: [{ timestamp: '2022-01-01T00:00:00+00:00', value: 5, taken_station_id: '9' }] })
    calls.find(c => c.path === '/api/values')!.answer(readings)
    await asked(3)
    expect(calls[2]!.query.stations).toBe('9')
    calls[2]!.answer({ values: [{ station_id: '9', timestamp: '2022-01-01T00:00:00+00:00', value: 5 }] })
  })

  it('gives up what is on its way, and the Retry, when the boxes then name no request', async () => {
    const { change, submit, get } = await mount()
    await submit()
    await asked(1)
    calls[0]!.fail()
    await settled(() => expect(get('live-estimate-error').exists()).toBe(true))
    await change('Latitude', '')
    await submit()
    expect(get('live-estimate-invalid').exists()).toBe(true)
    expect(get('live-estimate-error').exists()).toBe(false)
    await change('Latitude', '50')
    await submit()
    await asked(2)
    await change('Latitude', '')
    await submit()
    calls[1]!.answer(estimate(99))
    await new Promise(resolve => setTimeout(resolve, 50))
    await flushPromises()
    expect(get('live-estimate-value').text()).toBe('10.0 °C')
    expect(get('live-estimate-status').text()).not.toContain('Asking')
  })

  it('folds its settings at first, and unfolds them to say why they name no request', async () => {
    const { change, radio, get } = await mount()
    const details = () => get('live-estimate-settings').element as HTMLDetailsElement
    expect(details().open).toBe(false)
    await change('Latitude', '')
    await radio('Summary')
    expect(details().open).toBe(true)
    expect(get('live-estimate-invalid').exists()).toBe(true)
    expect(calls).toHaveLength(0)
  })

  it('calls the value of a summary a summary, not an estimate', async () => {
    const { wrapper, radio } = await mount()
    const words = () => [wrapper.find('tbody tr:last-child').text(), wrapper.find('[data-testid="live-estimate-legend"]').text()].join(' ')
    expect(words()).toContain('Estimate')
    await radio('Summary')
    expect(words()).toContain('Summary')
    expect(words()).not.toContain('Estimate')
  })

  it('links the same request in the Explorer', async () => {
    const { get } = await mount()
    expect(get('live-estimate-explorer').attributes('href')).toContain('mode=interpolation')
    expect(get('live-estimate-explorer').attributes('href')).toContain('lat=50&lon=8.9')
  })
})

describe('the places to pick (GH-5191)', () => {
  const press = async (wrapper: Awaited<ReturnType<typeof mount>>['wrapper'], name: string) => {
    await wrapper.find('[data-testid="live-estimate-places"]').findAll('button').find(b => b.text() === name)!.trigger('click')
    await flushPromises()
  }
  const pressed = (wrapper: Awaited<ReturnType<typeof mount>>['wrapper']) =>
    wrapper.find('[data-testid="live-estimate-places"]').findAll('button').filter(b => b.attributes('aria-pressed') === 'true').map(b => b.text())

  it('stand outside the settings, the recorded one marked', async () => {
    const { wrapper, get } = await mount()

    expect(get('live-estimate-places').findAll('button').map(b => b.text())).toEqual(['Frankfurt', 'Hamburg', 'Munich', 'Berlin', 'Harz, 800 m', 'Your own point'])
    expect(get('live-estimate-settings').find('[data-testid="live-estimate-places"]').exists()).toBe(false)
    expect(pressed(wrapper)).toEqual(['Frankfurt'])
    expect(wrapper.text()).toContain('Pick a place, or click anywhere on the map in Germany.')
  })

  it('ask the API for the place pressed, with its height, and Frankfurt asks nothing', async () => {
    const { wrapper, get, change, submit } = await mount()

    await press(wrapper, 'Harz, 800 m')
    await asked(1)
    expect(calls[0]!.query).toMatchObject({ latitude: '51.8', longitude: '10.6', elevation: '800', timestamp: '2022-01-01/2022-01-31' })
    expect(pressed(wrapper)).toEqual(['Harz, 800 m'])
    await answer(7)
    await settled(() => expect(get('live-estimate-value').text()).toBe('7.0 °C'))

    await press(wrapper, 'Frankfurt')
    expect(get('live-estimate-value').text()).toBe('10.0 °C')
    expect(get('live-estimate-status').text()).toContain('Recorded example.')
    expect(calls).toHaveLength(2)

    // the height of a place left is not the next point's, and a point moved is no place
    await press(wrapper, 'Harz, 800 m')
    await asked(3)
    await press(wrapper, 'Hamburg')
    await asked(4)
    expect(calls[3]!.query).toMatchObject({ latitude: '53.6', longitude: '10' })
    expect(calls[3]!.query).not.toHaveProperty('elevation')
    await change('Latitude', '52')
    await submit()
    await asked(5)
    expect(pressed(wrapper)).toEqual(['Your own point'])
    await press(wrapper, 'Berlin')
    expect(pressed(wrapper)).toEqual(['Berlin'])
  })

  it('open the settings at the latitude for a point of one\'s own, which asks nothing by itself', async () => {
    const { wrapper, get } = await mount()
    document.body.appendChild(wrapper.element)

    await press(wrapper, 'Your own point')

    expect((get('live-estimate-settings').element as HTMLDetailsElement).open).toBe(true)
    expect(document.activeElement).toBe(get('live-estimate-settings').findAll('input')[0]!.element)
    expect(pressed(wrapper)).toEqual(['Frankfurt'])
    expect(calls).toHaveLength(0)
    wrapper.element.remove()
  })

  it('take the height of a place back when other coordinates are typed', async () => {
    const { wrapper, change, submit } = await mount()

    await press(wrapper, 'Harz, 800 m')
    await asked(1)
    await change('Latitude', '53.5')
    await submit()
    await asked(2)

    expect(calls[1]!.query).toMatchObject({ latitude: '53.5' })
    expect(calls[1]!.query).not.toHaveProperty('elevation')
  })

  it('give a point its ground height for station pressure', async () => {
    const { wrapper, change } = await mount()

    await change('Quantity', 'pressure_air_site_mean')
    await asked(1)
    await press(wrapper, 'Munich')
    await asked(2)

    expect(calls[1]!.query).toMatchObject({ latitude: '48.14', elevation: '520' })
  })

  const nothing = (code: string) => {
    const none = estimate(null)
    return { ...none, metadata: { ...none.metadata, warnings: [{ code, message: 'Technical.' }] } }
  }

  it('show the stations within reach of a point they do not surround, say why, and offer the summary', async () => {
    const { wrapper, get, change, submit } = await mount()

    await change('Latitude', '54.91')
    await change('Height', '40')
    await submit()
    await asked(1)
    calls[0]!.answer(nothing('point-not-surrounded'))
    await asked(2)
    expect(calls[1]!.query).toMatchObject({ latitude: '54.91', distance: '40' })
    expect(calls[1]!.query).not.toHaveProperty('stations')
    // one of them has no reading, and nothing to show
    calls[1]!.answer({ stations: STATIONS, values: readings.values.slice(0, 3) })

    await settled(() => expect(get('live-estimate-empty').text()).toContain('do not surround this point'))
    expect(get('live-estimate-empty').text()).not.toContain('Technical.')
    const rows = wrapper.findAll('tbody tr')
    expect(rows).toHaveLength(4)
    expect(rows[0]!.text()).toContain('none')
    expect(get('live-estimate-value').text()).toBe('no value')
    // there is no estimate that could be brought to the height
    expect(wrapper.text()).not.toContain('is brought to')
    expect(get('live-estimate-legend').text()).not.toContain('Estimate')

    await get('live-estimate-empty').find('button').trigger('click')
    await asked(3)
    expect(calls[2]!.path).toMatch(/summarize|values/)
  })

  it('leave chart, slider and table away where no station is in reach', async () => {
    const { wrapper, get, change, submit } = await mount()

    await change('Latitude', '56')
    await submit()
    await asked(1)
    calls[0]!.answer(nothing('no-station-within-distance'))

    await settled(() => expect(get('live-estimate-empty').text()).toContain('click inside Germany'))
    expect(get('live-estimate-empty').find('button').exists()).toBe(false)
    expect(get('live-estimate-table').exists()).toBe(false)
    expect(get('live-estimate-legend').exists()).toBe(false)
    expect(wrapper.find('input[type="range"]').exists()).toBe(false)
    expect(calls).toHaveLength(1)
  })
})

describe('the comparison of a station (GH-5196)', () => {
  const at = (id: string, name: string, latitude: number, longitude: number, distance: number) =>
    ({ station_id: id, name, latitude, longitude, elevation: 108, distance, start_timestamp: '2000-01-01T00:00:00+00:00', end_timestamp: '2026-01-01T00:00:00+00:00' })
  // Kahl/Main of the recorded example, three stations around it and one within 1 km
  const around = [
    at('02480', 'Kahl/Main', 50.0643, 8.993, 0),
    at('n', 'North', 50.15, 8.99, 9.5),
    at('se', 'South East', 50.0, 9.1, 10),
    at('sw', 'South West', 50.0, 8.9, 10),
    at('near', 'Next door', 50.066, 8.993, 0.2),
  ]
  const answerOf = (warnings: { code: string }[] = []) => {
    const values = { '02480': 5, 'n': 3, 'se': 3, 'sw': 3, 'near': 9 }
    return {
      metadata: { provider: { attribution: 'Source: Stub', license: null }, parameters: [{ unit_symbol: '°C' }], warnings },
      stations: around,
      values: Object.entries(values).map(([station_id, value]) => ({ station_id, timestamp: '2022-01-01T00:00:00+00:00', value })),
    }
  }
  type Wrapper = Awaited<ReturnType<typeof mount>>['wrapper']
  const nameButton = (wrapper: Wrapper, name: string) => wrapper.find(`tbody button[aria-label^="${name}:"]`)
  async function click(wrapper: Wrapper, name: string) {
    await nameButton(wrapper, name).trigger('click')
    await flushPromises()
  }
  const roles = (wrapper: Wrapper) => Object.fromEntries(wrapper.findAll('tbody tr').map(tr => [tr.find('th').text().replace(/\d+\.\d km.*$/, '').trim(), tr.findAll('td').at(-1)!.text()]))

  it('asks one request for the readings around the station, and shows it against the estimate without it', async () => {
    const { wrapper, get } = await mount()
    expect(wrapper.text()).toContain('Click a station')

    await click(wrapper, 'Kahl/Main')
    await asked(1)
    expect(calls[0]!.path).toBe('/api/values')
    expect(calls[0]!.query).toMatchObject({ latitude: '50.0643', longitude: '8.993', distance: '40', with_metadata: 'true', timestamp: '2022-01-01/2022-01-31' })
    calls[0]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-value').text()).toBe('3.0 °C'))

    expect(calls).toHaveLength(1)
    expect(get('live-estimate-status').text()).toContain('at Kahl/Main, measured and estimated without it')
    expect(get('live-estimate-status').text()).toContain('The estimate is 2.0 °C off on average, over the one of 31 days that has a reading and an estimate.')
    expect(get('live-estimate-difference').text()).toContain('2.0 °C off on average')
    expect(get('live-estimate-difference').text()).toContain('No estimate on 30 of 31 days')
    expect(get('live-estimate-legend').text()).toContain('Measured at Kahl/Main')
    expect(get('live-estimate-legend').text()).toContain('Estimate without it')
    expect(roles(wrapper)).toMatchObject({ 'Kahl/Main': 'left out', 'Next door': 'left out', 'Estimate without it': '' })
    expect(wrapper.text()).toContain('Left out as well, as it would answer for it: Next door.')
    // the station compared is no button, and the Explorer cannot leave it out
    expect(nameButton(wrapper, 'Kahl/Main').exists()).toBe(false)
    expect(get('live-estimate-explorer').exists()).toBe(false)
    expect(get('live-estimate-places').findAll('button[aria-pressed="true"]')).toHaveLength(0)
  })

  it('says only the number of days where none is missing', async () => {
    const { wrapper, get } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    const answer = answerOf()
    const days = Array.from({ length: 31 }, (_, day) => `2022-01-${String(day + 1).padStart(2, '0')}T00:00:00+00:00`)
    calls[0]!.answer({ ...answer, values: days.flatMap(timestamp => answer.values.map(row => ({ ...row, timestamp }))) })
    await settled(() => expect(get('live-estimate-difference').text()).toContain('2.0 °C off on average, over 31 days.'))
  })

  it('goes back to the point the reader had, which asks nothing', async () => {
    const { wrapper, get } = await mount()
    expect(get('live-estimate-back').exists()).toBe(false)
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    calls[0]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-value').text()).toBe('3.0 °C'))
    // a second station keeps the way back to the point, not to the first station
    await click(wrapper, 'North')
    await asked(2)

    expect(get('live-estimate-back').text()).toBe('Back to Frankfurt')
    await get('live-estimate-back').trigger('click')
    await flushPromises()

    expect(calls).toHaveLength(2)
    expect(get('live-estimate-status').text()).toContain('Recorded example. Interpolation')
    expect(get('live-estimate-value').text()).toBe('10.0 °C')
    expect(get('live-estimate-back').exists()).toBe(false)
    // and what was on its way changes nothing
    calls[1]!.answer(answerOf())
    await new Promise(resolve => setTimeout(resolve, 50))
    await flushPromises()
    expect(get('live-estimate-value').text()).toBe('10.0 °C')
  })

  it('works another height out without asking, and asks anew for other days', async () => {
    const { wrapper, get, change, submit } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    calls[0]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-value').text()).toBe('3.0 °C'))

    await change('Height', '8')
    await submit()
    expect(get('live-estimate-value').text()).toBe('3.7 °C')
    expect(calls).toHaveLength(1)

    await change('Last day', '2022-01-02')
    await submit()
    await asked(2)
    expect(calls[1]!.path).toBe('/api/values')
    expect(calls[1]!.query.timestamp).toBe('2022-01-01/2022-01-02')
  })

  it('ends with another point, and with the other method', async () => {
    const { wrapper, get, change, submit, radio } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    calls[0]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-back').exists()).toBe(true))

    await change('Latitude', '50.2')
    await submit()
    await asked(2)
    expect(calls[1]!.path).toBe('/api/interpolate')
    expect(get('live-estimate-back').exists()).toBe(false)

    await radio('Summary')
    expect(wrapper.find('tbody button').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Click a station')
  })

  it('starts the other method from the point the reader had', async () => {
    const { wrapper, get, radio } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    calls[0]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-back').exists()).toBe(true))

    await radio('Summary')

    // the recorded summary, at the point left
    expect(get('live-estimate-status').text()).toContain('Recorded example. Summary')
    expect(calls).toHaveLength(1)
  })

  it('shows no estimate where readings are missing from the answer, and asks again on Retry', async () => {
    const { wrapper, get } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    calls[0]!.answer(answerOf([{ code: 'file-skipped' }]))
    await settled(() => expect(get('live-estimate-error').exists()).toBe(true))
    expect(get('live-estimate-error').text()).toContain('Not all readings around the station could be loaded')
    expect(get('live-estimate-value').text()).toBe('10.0 °C')
    // the way back is there although no comparison is
    expect(get('live-estimate-back').exists()).toBe(true)

    await wrapper.findAll('button').find(b => b.text() === 'Retry')!.trigger('click')
    await asked(2)
    expect(calls[1]!.query).toEqual(calls[0]!.query)
    calls[1]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-value').text()).toBe('3.0 °C'))
    expect(get('live-estimate-error').exists()).toBe(false)
  })

  const press = async (wrapper: Wrapper, name: string) => {
    await wrapper.find('[data-testid="live-estimate-places"]').findAll('button').find(b => b.text() === name)!.trigger('click')
    await flushPromises()
  }

  it('goes back to what is shown, not to a request still on its way', async () => {
    const { wrapper, get } = await mount()
    await press(wrapper, 'Harz, 800 m')
    await asked(1)
    await click(wrapper, 'Kahl/Main')
    await asked(2)

    await get('live-estimate-back').trigger('click')
    await flushPromises()

    expect(get('live-estimate-status').text()).toContain('Recorded example.')
    expect(get('live-estimate-places').findAll('button[aria-pressed="true"]').map(b => b.text())).toEqual(['Frankfurt'])
    expect((get('live-estimate-settings').findAll('input')[2]!.element as HTMLInputElement).value).toBe('')
  })

  it('keeps the way back to the point when a place then asked for fails, and another station is clicked', async () => {
    const { wrapper, get } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    calls[0]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-value').text()).toBe('3.0 °C'))

    await press(wrapper, 'Hamburg')
    await asked(2)
    calls[1]!.fail()
    await settled(() => expect(get('live-estimate-error').exists()).toBe(true))
    expect(get('live-estimate-back').text()).toBe('Back to Frankfurt')
    await click(wrapper, 'North')
    await asked(3)
    await get('live-estimate-back').trigger('click')
    await flushPromises()

    expect(get('live-estimate-status').text()).toContain('Recorded example.')
    expect(get('live-estimate-value').text()).toBe('10.0 °C')
    expect(get('live-estimate-back').exists()).toBe(false)
  })

  it('asks for a station again where its request failed', async () => {
    const { wrapper, get } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    await click(wrapper, 'Kahl/Main')
    expect(calls).toHaveLength(1)
    calls[0]!.fail()
    await settled(() => expect(get('live-estimate-error').exists()).toBe(true))

    await click(wrapper, 'Kahl/Main')
    await asked(2)
  })

  it('gives up what is on its way when another height is worked out at once', async () => {
    const { wrapper, get, change, submit } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    calls[0]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-value').text()).toBe('3.0 °C'))
    await change('Last day', '2022-01-02')
    await submit()
    await asked(2)

    await change('Last day', '2022-01-31')
    await change('Height', '8')
    await submit()
    calls[1]!.answer(answerOf())
    await new Promise(resolve => setTimeout(resolve, 50))
    await flushPromises()

    expect(get('live-estimate-value').text()).toBe('3.7 °C')
    expect(get('live-estimate-status').text()).not.toContain('Asking')
  })

  it('returns to the station still drawn after another one failed, without asking', async () => {
    const { wrapper, get, change, submit } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    calls[0]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-value').text()).toBe('3.0 °C'))
    await change('Height', '8')
    await submit()
    await click(wrapper, 'North')
    await asked(2)
    calls[1]!.fail()
    await settled(() => expect(get('live-estimate-error').exists()).toBe(true))

    await click(wrapper, 'Kahl/Main')

    expect(calls).toHaveLength(2)
    expect(get('live-estimate-error').exists()).toBe(false)
    const box = (at: number) => (get('live-estimate-settings').findAll('input')[at]!.element as HTMLInputElement).value
    expect(box(0)).toBe('50.0643')
    // the height the answer drawn was made for, not the station's own
    expect(box(2)).toBe('8')
    expect(get('live-estimate-value').text()).toBe('3.7 °C')
    expect(nameButton(wrapper, 'Kahl/Main').exists()).toBe(false)
  })

  it('lets the station drawn be clicked where other days for it failed, which restores its days', async () => {
    const { wrapper, get, change, submit } = await mount()
    await click(wrapper, 'Kahl/Main')
    await asked(1)
    calls[0]!.answer(answerOf())
    await settled(() => expect(get('live-estimate-value').text()).toBe('3.0 °C'))
    await change('Last day', '2022-01-02')
    await submit()
    await asked(2)
    calls[1]!.fail()
    await settled(() => expect(get('live-estimate-error').exists()).toBe(true))

    await click(wrapper, 'Kahl/Main')

    expect(calls).toHaveLength(2)
    expect(get('live-estimate-error').exists()).toBe(false)
    expect((get('live-estimate-settings').findAll('input')[4]!.element as HTMLInputElement).value).toBe('2022-01-31')
  })

  // precipitation takes no height, and its box is hidden but keeps one for the next quantity
  it('keeps the station\'s height through a return to its comparison of precipitation', async () => {
    const { wrapper, change } = await mount()
    await change('Quantity', 'precipitation_amount')
    await asked(1)
    await answer(1)
    await settled(() => expect(nameButton(wrapper, 'Alpha').exists()).toBe(true))
    await click(wrapper, 'Alpha')
    await asked(3)
    calls[2]!.answer({
      ...answerOf(),
      stations: [at('1', 'Alpha', 50.1, 8.9, 0), at('2', 'Beta', 49.95, 9.0, 17)],
      values: ['1', '2'].map(station_id => ({ station_id, timestamp: '2022-01-01T00:00:00+00:00', value: 3 })),
    })
    await settled(() => expect(wrapper.text()).toContain('at Alpha, measured'))
    // Beta's request is on its way when the reader goes back to Alpha
    await click(wrapper, 'Beta')
    await asked(4)
    await click(wrapper, 'Alpha')
    expect(calls).toHaveLength(4)
    await change('Quantity', 'temperature_air_mean_2m')
    await asked(5)
    await change('Quantity', 'pressure_air_site_mean')
    await asked(6)
    expect((wrapper.findAll('[data-testid="live-estimate-settings"] input')[2]!.element as HTMLInputElement).value).toBe('100')
  })

  it('gives back the height of a place that was showing precipitation', async () => {
    const { wrapper, get, change } = await mount()
    await press(wrapper, 'Harz, 800 m')
    await asked(1)
    await answer(1)
    await change('Quantity', 'precipitation_amount')
    await asked(3)
    await answer(2)
    await settled(() => expect(get('live-estimate-value').text()).toBe('2.0 °C'))
    await click(wrapper, 'Alpha')
    await asked(5)
    await get('live-estimate-back').trigger('click')
    await flushPromises()

    await change('Quantity', 'temperature_air_mean_2m')
    await asked(6)

    expect(calls[5]!.query).toMatchObject({ latitude: '51.8', elevation: '800' })
  })
})
