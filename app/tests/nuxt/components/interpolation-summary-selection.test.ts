import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { getQuery, setResponseStatus } from 'h3'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'
import InterpolationSummarySelection from '~/components/InterpolationSummarySelection.vue'
import { CATALOGUE_TIMEOUT_MS } from '~/utils/within-deadline'

const parameterSelection = {
  provider: 'dwd',
  network: 'observation',
  resolution: 'daily' as const,
  dataset: 'climate_summary',
  parameters: ['temperature_air_mean_2m'],
}

const feldberg = {
  station_id: '02290',
  name: 'Feldberg',
  region: 'Baden-Württemberg',
  latitude: 47.9,
  longitude: 8.0,
  elevation: 1000,
}

registerEndpoint('/api/stations', () => ({ stations: [feldberg] }))
registerEndpoint('/api/providers', () => ({ providers: [{ provider: 'dwd', networks: [{ network: 'observation', extent: { scope: 'national', continents: ['europe'], bbox: [5.9, 47.2, 15.1, 55.1] } }] }] }))

/**
 * Hold the model the way a parent does, so the component's writes come back to it.
 *
 * Through a ref rather than `setProps`, which lands a tick later and would have the component
 * reading a model it has already written to.
 */
async function selection(source: 'manual' | 'station') {
  const model = ref<Record<string, unknown>>({ source })
  const wrapper = await mountSuspended(defineComponent({
    setup: () => () => h(InterpolationSummarySelection as never, {
      'parameterSelection': parameterSelection,
      'modelValue': model.value,
      'onUpdate:modelValue': (value: Record<string, unknown>) => { model.value = value },
    }),
  }), { attachTo: document.body })
  // the tests assign the station directly, so nothing waits on the station list
  await flushPromises()
  const inner = wrapper.findComponent(InterpolationSummarySelection)
  return { wrapper, model, vm: inner.vm as any }
}

/** The watchers settle over a few ticks, one feeding the next. */
async function settle() {
  for (let index = 0; index < 6; index++)
    await nextTick()
}

describe('choosing the point an interpolation answers for', () => {
  it('keeps the station\'s elevation when its own source button is clicked again', async () => {
    // the button was treated as a change whichever source it named, so clicking the active one
    // dropped the elevation of a station that stayed selected: nothing moved on screen and the next
    // answer came back uncorrected, which at 1000 m is six degrees of air temperature
    const { model, vm } = await selection('station')
    vm.selectedStation = feldberg
    await settle()
    expect(model.value.elevation).toBe(1000)

    vm.setSource('station')
    await settle()
    expect(model.value.elevation).toBe(1000)
  })

  it('keeps hand-typed coordinates when the station source has nothing to offer', async () => {
    // clicking through to the station list and back was taking the empty answer of a select with
    // nothing chosen in it, and clearing coordinates someone had just typed
    const { model, vm } = await selection('manual')
    vm.latitudeInput = '52.52'
    vm.longitudeInput = '13.40'
    await settle()
    expect(model.value.latitude).toBe(52.52)

    vm.setSource('station')
    await settle()
    vm.setSource('manual')
    await settle()
    expect(model.value.latitude).toBe(52.52)
    expect(model.value.longitude).toBe(13.4)
  })

  it('lets go of a station the parent has cleared', async () => {
    // a provider or dataset change replaces the whole model, and a select still holding the old
    // station would write it back for a dataset that may not have it
    const { model, vm } = await selection('station')
    vm.selectedStation = feldberg
    await settle()
    expect(model.value.station).toBeTruthy()

    model.value = { source: 'manual' }
    await settle()
    vm.setSource('station')
    await settle()
    expect(model.value.station).toBeUndefined()
  })

  it('names the station\'s elevation again on returning to it', async () => {
    // the station never leaves the select, so its own watcher stays silent -- and the elevation
    // would otherwise stay empty against a form showing the station and its coordinates
    const { model, vm } = await selection('station')
    vm.selectedStation = feldberg
    await settle()

    vm.setSource('manual')
    await settle()
    expect(model.value.elevation).toBeUndefined()

    vm.setSource('station')
    await settle()
    expect(model.value.elevation).toBe(1000)
  })
})

describe('a chosen station whose list gives no height (GH-5158)', () => {
  it('says so in the empty elevation box, and takes a height typed there', async () => {
    const { wrapper, model, vm } = await selection('station')
    onTestFinished(() => wrapper.unmount())
    expect(wrapper.find('input[placeholder="e.g. 34"]').exists()).toBe(true)
    vm.selectedStation = { ...feldberg, elevation: 0 }
    await settle()
    const box = wrapper.find('input[placeholder="Height not given"]')
    expect((box.element as HTMLInputElement).value).toBe('')
    expect(model.value.elevation).toBeUndefined()

    await box.setValue('830')
    await settle()
    expect(model.value.elevation).toBe(830)
  })
})

describe('the source of the point tells which button is chosen (GH-3989)', () => {
  it('is a group named Source, whose pressed button follows the source', async () => {
    const { wrapper, model } = await selection('manual')
    const group = wrapper.find('[role="group"]')
    const label = wrapper.find(`#${group.attributes('aria-labelledby')}`)
    expect(label.text()).toBe('Source:')
    const pressed = () => group.findAll('button').map(b => [b.text(), b.attributes('aria-pressed')])
    expect(pressed()).toEqual([[expect.any(String), 'true'], [expect.any(String), 'false']])

    await group.findAll('button')[1]!.trigger('click')
    await settle()
    expect(model.value.source).toBe('station')
    expect(pressed()).toEqual([[expect.any(String), 'false'], [expect.any(String), 'true']])
    wrapper.unmount()
  })
})

describe('the interpolation\'s station picker with postcode stations', () => {
  // dwd/derived climate_correction_factor's stations are postcodes, sent with a null name and a
  // null position
  const postcode = { station_id: '01067', name: null, region: null, latitude: null, longitude: null, elevation: null }

  it('labels a station without a name by its id', async () => {
    const nameless = { ...postcode, station_id: '01069', latitude: 51.0, longitude: 13.7 }
    const { wrapper, vm } = await selection('station')
    vm.stationsData = { stations: [nameless, feldberg] }
    vm.selectedStation = nameless
    await settle()

    expect(vm.stationItems.map((i: { label: string }) => i.label)).toEqual(['01069', 'Feldberg (02290)'])
    expect(vm.selectedStationItem.label).toBe('01069')
    wrapper.unmount()
  })

  it('leaves a station without a position out, as it has no point to offer', async () => {
    // chosen, it showed as the source of the point, yet left the point unset: Fetch stayed
    // disabled with nothing saying why
    const { wrapper, vm } = await selection('station')
    vm.stationsData = { stations: [postcode, feldberg, { ...postcode, station_id: '01069', latitude: 51.0 }] }
    await settle()

    expect(vm.stationItems.map((i: { value: string }) => i.value)).toEqual(['02290'])
    wrapper.unmount()
  })
})

describe('the interpolation\'s station list that could not be fetched', () => {
  it('asks /api/stations once for a request answered with a 500', async () => {
    // counted at the endpoint, which a request reaches however it is made
    let asked = 0
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      asked++
      setResponseStatus(event, 500)
      return { detail: 'Upstream failed' }
    }))
    // a dataset of its own, so the list is not the one the tests above leave mounted
    const wrapper = await mountSuspended(InterpolationSummarySelection, {
      props: { parameterSelection: { ...parameterSelection, dataset: 'kl' }, modelValue: { source: 'station' } },
    })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    // a request asked again is under way until its second answer
    await vi.waitFor(() => {
      expect(asked).toBeGreaterThan(0)
      expect(vm.stationsPending).toBe(false)
    })
    expect(asked).toBe(1)
  })
})

describe('the interpolation\'s station list answered with a 503 once', () => {
  it('asks /api/stations once more, and lists what that answer brings', async () => {
    // a 503 the first time only, as a proxy gives while the backend restarts
    let asked = 0
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      asked++
      if (asked === 1) {
        setResponseStatus(event, 503)
        return { detail: 'Service Unavailable' }
      }
      return { stations: [feldberg] }
    }))
    // a dataset of its own, so the list is not one the tests above leave mounted
    const wrapper = await mountSuspended(InterpolationSummarySelection, {
      props: { parameterSelection: { ...parameterSelection, dataset: 'more_precip' }, modelValue: { source: 'station' } },
    })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    await vi.waitFor(() => expect(vm.allStations).toHaveLength(1))
    expect(asked).toBe(2)
  })
})

describe('the interpolation\'s station list on a change of dataset', () => {
  it('asks /api/stations once for the new dataset', async () => {
    // useFetch refetched on its own as the query changed, and the watcher on the selection refreshed
    // as well: the endpoint saw the new dataset twice
    const asked: unknown[] = []
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      asked.push(getQuery(event).parameters)
      return { stations: [feldberg] }
    }))
    // datasets of their own, so neither list is one the tests above leave mounted
    const selected = ref({ ...parameterSelection, dataset: 'water_equiv' })
    const wrapper = await mountSuspended(defineComponent({
      setup: () => () => h(InterpolationSummarySelection as never, { parameterSelection: selected.value, modelValue: { source: 'station' } }),
    }))
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.findComponent(InterpolationSummarySelection).vm as any
    await vi.waitFor(() => expect(vm.allStations).toHaveLength(1))

    // as ParameterSelection updates it: the new dataset with the old parameters, then its own
    // parameters a tick later
    selected.value = { ...selected.value, dataset: 'weather_phenomena' }
    await nextTick()
    selected.value = { ...selected.value, parameters: ['weather_phenomenon_fog'] }
    await vi.waitFor(() => {
      expect(asked).toContain('daily/weather_phenomena')
      expect(vm.stationsPending).toBe(false)
    })
    await flushPromises()
    expect(asked).toEqual(['daily/water_equiv', 'daily/weather_phenomena'])
  })

  it('lets go of the last dataset\'s list once no dataset is chosen', async () => {
    // a change of resolution leaves no dataset and no parameters, and useFetch carried the last list
    // over to the query it no longer fetched: its stations stayed on offer
    onTestFinished(registerEndpoint('/api/stations', () => ({ stations: [feldberg] })))
    const selected = ref<Record<string, unknown>>({ ...parameterSelection, dataset: 'wind_extreme' })
    const wrapper = await mountSuspended(defineComponent({
      setup: () => () => h(InterpolationSummarySelection as never, { parameterSelection: selected.value, modelValue: { source: 'station' } }),
    }))
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.findComponent(InterpolationSummarySelection).vm as any
    await vi.waitFor(() => expect(vm.allStations).toHaveLength(1))

    selected.value = { ...selected.value, resolution: 'hourly', dataset: undefined, parameters: [] }
    await vi.waitFor(() => expect(vm.allStations).toEqual([]))
  })
})

describe('the interpolation\'s station picker whose list could not be fetched', () => {
  it('says the stations could not be loaded, and asks for them again on Retry', async () => {
    // the select was left empty with nothing said, and nothing asked again until the selection
    // wanted another list. Two failures, then the stations, held on a gate so the picker can be
    // seen while Retry's request is out
    let asked = 0
    let release!: () => void
    const gate = new Promise<void>((resolve) => {
      release = resolve
    })
    onTestFinished(() => release())
    onTestFinished(registerEndpoint('/api/stations', async (event) => {
      asked++
      if (asked <= 2) {
        setResponseStatus(event, 500)
        return { detail: 'Upstream failed' }
      }
      await gate
      return { stations: [feldberg] }
    }))
    // a dataset of its own, so the list is not one the tests above leave mounted
    const wrapper = await mountSuspended(InterpolationSummarySelection, {
      props: { parameterSelection: { ...parameterSelection, dataset: 'solar' }, modelValue: { source: 'station' } },
      attachTo: document.body,
    })
    onTestFinished(() => wrapper.unmount())
    const vm = wrapper.vm as any
    const alert = () => wrapper.find('[role="alert"]')
    const retry = () => wrapper.findAll('button').find(b => b.text() === 'Retry')

    await vi.waitFor(() => expect(alert().exists() && alert().text()).toBe('Failed to load stations.'))
    expect(asked).toBe(1)
    const firstAlert = alert().element

    // a Retry that fails too is announced again, by a notice mounted anew
    ;(retry()!.element as HTMLElement).focus()
    await retry()!.trigger('click')
    await vi.waitFor(() => {
      expect(asked).toBe(2)
      expect(vm.stationsPending).toBe(false)
      expect(alert().exists()).toBe(true)
    })
    expect(alert().element).not.toBe(firstAlert)

    // useFetch keeps the error until the next answer: while that is out, the picker says it is
    // loading, not that loading failed, and the Retry pressed keeps its focus
    const button = retry()!.element as HTMLElement
    button.focus()
    await retry()!.trigger('click')
    await vi.waitFor(() => {
      expect(asked).toBe(3)
      expect(wrapper.text()).toContain('Loading stations')
      expect(alert().exists()).toBe(false)
    })
    expect(retry()?.element).toBe(button)
    expect(document.activeElement).toBe(button)
    // pressed again meanwhile, it leaves the request out alone rather than asking anew
    await retry()!.trigger('click')

    release()
    await vi.waitFor(() => expect(vm.allStations).toHaveLength(1))
    expect(asked).toBe(3)
    expect(alert().exists()).toBe(false)
    expect(retry()).toBeUndefined()
  })
})

describe('the interpolation\'s station picker with no station to offer', () => {
  const notice = 'No station with a position found for the selected parameters.'
  // dwd/derived climate_correction_factor's stations are postcodes, sent with a null position
  const postcode = { station_id: '01067', name: null, region: null, latitude: null, longitude: null, elevation: null }

  /** Mount the picker on a dataset of its own, so its list is not one another test left mounted. */
  async function picker(dataset: string) {
    const wrapper = await mountSuspended(InterpolationSummarySelection, {
      props: { parameterSelection: { ...parameterSelection, dataset }, modelValue: { source: 'station' } },
    })
    onTestFinished(() => wrapper.unmount())
    return { wrapper, vm: wrapper.vm as any }
  }

  it('says so when no station of the list has a position', async () => {
    // the select opened empty with nothing said why
    onTestFinished(registerEndpoint('/api/stations', () => ({
      stations: [postcode, { ...postcode, station_id: '01069' }],
    })))
    const { wrapper, vm } = await picker('climate_correction_factor')

    await vi.waitFor(() => expect(vm.allStations).toHaveLength(2))
    expect(vm.stationItems).toEqual([])
    await vi.waitFor(() => expect(wrapper.text()).toContain(notice))

    // and the select is described by it, so it is heard on reaching the select
    const help = wrapper.find('[data-slot="help"]')
    expect(help.text()).toBe(notice)
    // the select is the control its field's label names
    const label = wrapper.findAll('label').find(l => l.text().includes('Select station for coordinates'))!
    const select = wrapper.find(`[id="${label.attributes('for')}"]`)
    expect(select.attributes('aria-describedby')!.split(' ')).toContain(help.attributes('id'))
  })

  it('says so when the list is empty', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => ({ stations: [] })))
    const { wrapper } = await picker('urban_temperature_air')

    await vi.waitFor(() => expect(wrapper.text()).toContain(notice))
  })

  it('says nothing of it when a station is on offer', async () => {
    onTestFinished(registerEndpoint('/api/stations', () => ({ stations: [postcode, feldberg] })))
    const { wrapper, vm } = await picker('urban_pressure')

    await vi.waitFor(() => expect(vm.stationItems).toHaveLength(1))
    expect(wrapper.text()).not.toContain(notice)
  })

  it('says nothing of it while the list is out', async () => {
    // held on a gate, so the picker can be seen before the list answers
    let release!: () => void
    const gate = new Promise<void>((resolve) => {
      release = resolve
    })
    onTestFinished(() => release())
    onTestFinished(registerEndpoint('/api/stations', async () => {
      await gate
      return { stations: [] }
    }))
    const { wrapper } = await picker('urban_wind')

    await vi.waitFor(() => expect(wrapper.text()).toContain('Loading stations'))
    expect(wrapper.text()).not.toContain(notice)

    release()
    await vi.waitFor(() => expect(wrapper.text()).toContain(notice))
  })

  it('says the list failed rather than that it is empty, until a Retry answers', async () => {
    // a failed list is empty too, and the Retry notice says what is wrong with it
    let asked = 0
    onTestFinished(registerEndpoint('/api/stations', (event) => {
      asked++
      if (asked === 1) {
        setResponseStatus(event, 500)
        return { detail: 'Upstream failed' }
      }
      return { stations: [] }
    }))
    const { wrapper } = await picker('urban_precipitation')
    const alert = () => wrapper.find('[role="alert"]')

    await vi.waitFor(() => expect(alert().exists() && alert().text()).toBe('Failed to load stations.'))
    expect(wrapper.text()).not.toContain(notice)

    await wrapper.findAll('button').find(b => b.text() === 'Retry')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain(notice))
    expect(alert().exists()).toBe(false)
  })
})

describe('the interpolation\'s station picker after a Retry', () => {
  // the focus Retry held fell to the page's body once a Retry that worked took the notice away
  const retry = () => [...document.body.querySelectorAll('button')].find(b => b.textContent?.trim() === 'Retry')

  /**
   * The picker on a dataset of its own, its first list failed, and a Retry pressed, its answer held
   * on a gate: the stations, or a failure again.
   */
  async function retried(dataset: string, again: 'stations' | 'failure') {
    let asked = 0
    let release!: () => void
    const gate = new Promise<void>((resolve) => {
      release = resolve
    })
    onTestFinished(() => release())
    onTestFinished(registerEndpoint('/api/stations', async (event) => {
      asked++
      if (asked > 1)
        await gate
      if (asked === 1 || again === 'failure') {
        setResponseStatus(event, 500)
        return { detail: 'Upstream failed' }
      }
      return { stations: [feldberg] }
    }))
    const wrapper = await mountSuspended(InterpolationSummarySelection, {
      props: { parameterSelection: { ...parameterSelection, dataset }, modelValue: { source: 'station' } },
      attachTo: document.body,
    })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(retry()).toBeDefined())
    const button = retry()!
    button.focus()
    button.click()
    await vi.waitFor(() => expect(asked).toBe(2))
    return { wrapper, vm: wrapper.vm as any, button, release }
  }

  /** The select, the control its field's label names. */
  function select(wrapper: Awaited<ReturnType<typeof retried>>['wrapper']) {
    // looked up in this picker: one another test left mounted has the same ids
    const label = wrapper.findAll('label').find(l => l.text().includes('Select station for coordinates'))!
    return wrapper.element.querySelector(`[id="${label.attributes('for')}"]`)
  }

  it('hands the focus on to the select once the list has come', async () => {
    const { wrapper, vm, release } = await retried('kl', 'stations')

    release()
    await vi.waitFor(() => expect(vm.allStations).toHaveLength(1))
    expect(retry()).toBeUndefined()
    await vi.waitFor(() => expect(select(wrapper)).not.toBeNull())
    await vi.waitFor(() => expect(document.activeElement).toBe(select(wrapper)))
  })

  it('leaves the focus where it was moved to meanwhile', async () => {
    const { wrapper, vm, release } = await retried('more_precip', 'stations')
    const elevation = wrapper.find('input[placeholder="e.g. 34"]').element as HTMLInputElement
    elevation.focus()

    release()
    await vi.waitFor(() => expect(vm.allStations).toHaveLength(1))
    await vi.waitFor(() => expect(select(wrapper)).not.toBeNull())
    await flushPromises()
    expect(document.activeElement).toBe(elevation)
  })

  it('keeps the focus on Retry where the list fails again', async () => {
    const { vm, button, release } = await retried('weather_phenomena', 'failure')

    release()
    await vi.waitFor(() => {
      expect(vm.stationsPending).toBe(false)
      expect(document.body.querySelector('[role="alert"]')).not.toBeNull()
    })
    await flushPromises()
    expect(retry()).toBe(button)
    expect(document.activeElement).toBe(button)
  })
})

// The placeholders say "e.g." in the language of the page; the coordinates in them keep their point
// in every language, as the number input takes one and the value is no prose (GH-2971)
describe('the interpolation\'s placeholders in the active language', () => {
  async function setLocale(locale: string) {
    const harness = await mountSuspended(defineComponent({
      setup: () => ({ setLocale: useI18n().setLocale }),
      render: () => h('div'),
    }))
    await (harness.vm as unknown as { setLocale: (locale: string) => Promise<void> }).setLocale(locale)
    harness.unmount()
  }

  afterEach(async () => {
    await setLocale('en')
  })

  it.each([
    ['en', 'e.g.'],
    ['de', 'z. B.'],
    ['de-hh', 't. B.'],
    ['lb', 'z.B.'],
    ['fr', 'p. ex.'],
    ['es', 'p. ej.'],
    ['it', 'es.'],
    ['nl', 'bijv.'],
    ['da', 'f.eks.'],
    ['pl', 'np.'],
    ['cs', 'např.'],
  ])('writes the examples of the coordinates and the elevation in %s with "%s"', async (locale, abbreviation) => {
    await setLocale(locale)
    const { wrapper } = await selection('manual')
    onTestFinished(() => wrapper.unmount())

    expect(wrapper.findAll('input').map(input => input.attributes('placeholder'))).toEqual([
      `${abbreviation} 52.5200`,
      `${abbreviation} 13.4050`,
      `${abbreviation} 34`,
    ])
  })

  it.each(['en', 'de', 'fr', 'pl'])('keeps the point in the coordinates it names in %s', async (locale) => {
    await setLocale(locale)
    const { wrapper, vm } = await selection('station')
    onTestFinished(() => wrapper.unmount())
    vm.selectedStation = feldberg
    await settle()

    // a position is copied into a map or a query: no decimal comma in any language
    expect(wrapper.text()).toContain('47.9000, 8.0000')
  })
})

// A place found by its name fills the point (GH-3791): its position, to the four decimals a link keeps, and itself, to be shown with it. A place has no
// height, so no elevation comes with it; where none is given the temperature is not corrected for height, which is said beside the point.
describe('a place found by its name as the point', () => {
  const badToelz = { id: 'N240109189', name: 'Bad Tölz', kind: 'town', region: 'Bayern, Germany', latitude: 47.76143, longitude: 11.55834 }

  it('fills the coordinates with its position to four decimals and keeps the place with them, with no elevation', async () => {
    const { wrapper, model, vm } = await selection('manual')
    onTestFinished(() => wrapper.unmount())
    vm.onPlace(badToelz)
    await settle()
    expect(model.value).toMatchObject({ source: 'manual', latitude: 47.7614, longitude: 11.5583, place: { name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.7614, longitude: 11.5583 } })
    expect(model.value.elevation).toBeUndefined()
    // the boxes follow the model, and typing nothing over them leaves the place
    expect(vm.latitudeInput).toBe('47.7614')
    expect(vm.longitudeInput).toBe('11.5583')
    expect(vm.elevationInput).toBe('')
    expect(wrapper.find('[data-testid="interpolation-place-name"]').text()).toBe('Bad Tölz')
    expect(wrapper.find('[data-testid="interpolation-place-region"]').text()).toBe('Bayern, Germany')
  })

  it('takes no elevation along, and leaves out one that was there: the readings are not brought to a height the place does not have', async () => {
    const { wrapper, model, vm } = await selection('manual')
    onTestFinished(() => wrapper.unmount())
    vm.elevationInput = '1000'
    await settle()
    expect(model.value.elevation).toBe(1000)
    vm.onPlace(badToelz)
    await settle()
    expect(model.value.elevation).toBeUndefined()
    expect(vm.elevationInput).toBe('')
  })

  it('says the temperature is not corrected for height, until an elevation is typed, which is the reader\'s own', async () => {
    const { wrapper, model, vm } = await selection('manual')
    onTestFinished(() => wrapper.unmount())
    expect(wrapper.find('[data-testid="interpolation-place-height"]').exists()).toBe(false)
    vm.onPlace(badToelz)
    await settle()
    expect(wrapper.find('[data-testid="interpolation-place-height"]').text()).toBe('A place has no height of its own, so the temperature is not corrected for height.')
    vm.elevationInput = '700'
    await settle()
    expect(model.value).toMatchObject({ elevation: 700, place: { name: 'Bad Tölz' } })
    expect(wrapper.find('[data-testid="interpolation-place-height"]').exists()).toBe(false)
  })

  it('is no longer the place once a coordinate is typed over, and stays where the same position is typed', async () => {
    const { wrapper, model, vm } = await selection('manual')
    onTestFinished(() => wrapper.unmount())
    vm.onPlace(badToelz)
    await settle()
    vm.latitudeInput = '47.7614'
    await settle()
    expect(model.value.place).toBeTruthy()
    vm.latitudeInput = '48.1'
    await settle()
    expect(model.value).toMatchObject({ latitude: 48.1, longitude: 11.5583 })
    expect(model.value.place).toBeUndefined()
    expect(wrapper.find('[data-testid="interpolation-place"]').exists()).toBe(false)
  })

  it('says in a polite status that the place was chosen and the coordinates filled in, and says nothing once it is gone', async () => {
    const { wrapper, vm } = await selection('manual')
    onTestFinished(() => wrapper.unmount())
    const status = wrapper.find('[data-testid="interpolation-place-status"]')
    expect(status.attributes('role')).toBe('status')
    expect(status.attributes('aria-live')).toBe('polite')
    expect(status.text()).toBe('')
    vm.onPlace(badToelz)
    await settle()
    expect(status.text()).toBe('Place chosen: Bad Tölz, Bayern, Germany. The coordinates are filled in.')
    await wrapper.find('[data-testid="interpolation-place"] button').trigger('click')
    await settle()
    expect(status.text()).toBe('')
  })

  it('is let go on a button that keeps the coordinates', async () => {
    const { wrapper, model, vm } = await selection('manual')
    onTestFinished(() => wrapper.unmount())
    vm.onPlace(badToelz)
    await settle()
    const forget = wrapper.find('[data-testid="interpolation-place"] button')
    expect(forget.attributes('aria-label')).toBe('Remove the place Bad Tölz and keep its coordinates')
    await forget.trigger('click')
    await settle()
    expect(model.value.place).toBeUndefined()
    expect(model.value).toMatchObject({ latitude: 47.7614, longitude: 11.5583 })
  })

  it('is let go where the point is given by a station instead, which has its own position and height', async () => {
    const { wrapper, model, vm } = await selection('manual')
    onTestFinished(() => wrapper.unmount())
    vm.onPlace(badToelz)
    await settle()
    vm.setSource('station')
    await settle()
    expect(model.value.place).toBeUndefined()
    vm.selectedStation = feldberg
    await settle()
    expect(model.value).toMatchObject({ source: 'station', latitude: 47.9, longitude: 8, elevation: 1000 })
    expect(model.value.place).toBeUndefined()
  })

  it('offers the field that finds a place for the coordinates only, not for a station', async () => {
    const { wrapper, vm } = await selection('manual')
    onTestFinished(() => wrapper.unmount())
    expect(wrapper.find('[data-testid="place-field"]').exists()).toBe(true)
    vm.setSource('station')
    await settle()
    expect(wrapper.find('[data-testid="place-field"]').exists()).toBe(false)
  })
})

describe('the interpolation\'s station list from a server that hangs (GH-5137)', () => {
  it('is given up, says so and offers a Retry that asks again', async () => {
    const deadline = new AbortController()
    const spy = vi.spyOn(AbortSignal, 'timeout').mockReturnValueOnce(deadline.signal)
    onTestFinished(() => spy.mockRestore())
    let asked = 0
    onTestFinished(registerEndpoint('/api/stations', () => ++asked === 1 ? new Promise(() => {}) : { stations: [feldberg] }))
    // a dataset of its own, so the list is not one the tests above leave mounted
    const wrapper = await mountSuspended(InterpolationSummarySelection, {
      props: { parameterSelection: { ...parameterSelection, dataset: 'wind' }, modelValue: { source: 'station' } },
      attachTo: document.body,
    })
    onTestFinished(() => wrapper.unmount())
    await vi.waitFor(() => expect(asked).toBe(1))
    expect(spy).toHaveBeenCalledWith(CATALOGUE_TIMEOUT_MS)

    deadline.abort(new DOMException('The operation timed out.', 'TimeoutError'))
    await vi.waitFor(() => expect(wrapper.find('[role="alert"]').text()).toBe('Failed to load stations.'))
    await wrapper.findAll('button').find(b => b.text() === 'Retry')!.trigger('click')
    await vi.waitFor(() => expect((wrapper.vm as any).stationItems).toHaveLength(1))
  })
})

describe('a point chosen on the map (GH-5204)', () => {
  it('fills the coordinates, drops station and height, and says that there is none', async () => {
    const { wrapper, model, vm } = await selection('station')
    vm.selectedStation = feldberg
    await settle()
    expect(model.value.elevation).toBe(1000)

    wrapper.findComponent({ name: 'PointMap' }).vm.$emit('pick', 50.1234, 8.5)
    await settle()
    expect(model.value).toMatchObject({ source: 'manual', latitude: 50.1234, longitude: 8.5, elevation: undefined, station: undefined })
    expect(wrapper.find('[data-testid="point-map-height"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="point-map-status"]').text()).toContain('50.1234, 8.5000')

    // a height typed is the reader's own, and coordinates typed over are no longer the map's
    vm.elevationInput = '200'
    await settle()
    expect(wrapper.find('[data-testid="point-map-height"]').exists()).toBe(false)
    vm.latitudeInput = '51'
    await settle()
    expect(wrapper.find('[data-testid="point-map-status"]').text()).toBe('')
  })

  it('opens on the box of the network\'s extent', async () => {
    const { wrapper } = await selection('manual')
    await wrapper.find('[data-testid="point-map-toggle"]').trigger('click')
    await vi.waitFor(() => expect(wrapper.findComponent({ name: 'PointMap' }).props('extent')).toEqual([[47.2, 5.9], [55.1, 15.1]]))
  })

  it('opens the map only when asked to', async () => {
    const { wrapper } = await selection('manual')
    const toggle = wrapper.find('[data-testid="point-map-toggle"]')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('[data-testid="point-map-centre"]').exists()).toBe(false)
    await toggle.trigger('click')
    expect(wrapper.find('[data-testid="point-map-centre"]').exists()).toBe(true)
  })
})
