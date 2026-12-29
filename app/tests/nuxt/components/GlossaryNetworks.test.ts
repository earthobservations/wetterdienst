import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { setResponseStatus } from 'h3'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtData } from '#app'
import { GlossaryNetworks } from '#components'
import { glossaryAnswer } from '../fixtures/coverage'
import { networksAnswer } from '../fixtures/providers'

const network = (provider: string, name = 'observation') => ({ provider, network: name, resolutions: ['daily', 'hourly'] })
const codes = ['dwd', 'aemet', 'eccc', 'fmi', 'geosphere', 'knmi', 'noaa']

let networks: unknown[] | undefined = []
let down = false
registerEndpoint('/api/glossary', (event) => {
  if (down) {
    setResponseStatus(event, 502)
    return {}
  }
  return glossaryAnswer([{ name: 'snow_depth', unit_type: 'length_short', unit: 'centimeter', unit_symbol: 'cm', description: '', ...(networks && { networks }) }])
})
registerEndpoint('/api/providers', () => networksAnswer(Object.fromEntries(codes.map(code => [code, { observation: code === 'aemet' ? { auth: true, configured: false } : {}, ...(code === 'dwd' ? { mosmix: { kind: 'forecast' as const } } : {}) }]))))

const mounted: Array<{ unmount: () => void }> = []
async function mount() {
  const wrapper = await mountSuspended(GlossaryNetworks, { props: { parameter: 'snow_depth' } })
  mounted.push(wrapper)
  return wrapper
}

beforeEach(() => {
  clearNuxtData()
  down = false
})
afterEach(() => {
  for (const wrapper of mounted.splice(0))
    wrapper.unmount()
})

describe('the networks of a parameter on the glossary (GH-4875)', () => {
  it('lists each with its resolutions as links into the Explorer, and none for one the server lacks the key of', async () => {
    networks = [network('dwd'), network('aemet')]
    const wrapper = await mount()
    await vi.waitFor(() => expect(wrapper.text()).toContain('2 networks'))
    const links = wrapper.findAll('a').map(link => link.attributes('href')).filter(href => href?.startsWith('/explorer'))
    expect(links).toEqual([
      '/explorer?provider=dwd&network=observation&resolution=daily&parameters=snow_depth',
      '/explorer?provider=dwd&network=observation&resolution=hourly&parameters=snow_depth',
    ])
    expect(wrapper.text()).toContain('2 networks. Pick a resolution to open it in the Explorer.')
    expect(wrapper.text()).toContain('Credentials required')
    // a badge and a code only where they tell something
    expect(wrapper.text()).not.toContain('Measurements')
    expect(wrapper.find('code').exists()).toBe(false)
    expect(wrapper.text()).toContain('A network without buttons needs a key that this server does not have.')
  })

  it('names the network where a provider has two of them, and the kind where it is no measurement', async () => {
    networks = [network('dwd'), network('dwd', 'mosmix'), network('noaa')]
    const wrapper = await mount()
    await vi.waitFor(() => expect(wrapper.findAll('li')).toHaveLength(3))
    expect(wrapper.findAll('code').map(code => code.text()).sort()).toEqual(['mosmix', 'observation'])
    expect(wrapper.text()).toContain('Forecasts')
  })

  it('shows five of seven, and the rest on a press', async () => {
    networks = codes.map(code => network(code))
    const wrapper = await mount()
    await vi.waitFor(() => expect(wrapper.findAll('li')).toHaveLength(5))
    await wrapper.findAll('button').find(button => button.text() === 'Show all 7')!.trigger('click')
    expect(wrapper.findAll('li')).toHaveLength(7)
  })

  it('says that no network has it', async () => {
    networks = []
    const wrapper = await mount()
    await vi.waitFor(() => expect(wrapper.text()).toBe('No network has this parameter.'))
  })

  it('shows nothing for a backend that knows no networks', async () => {
    networks = undefined
    const wrapper = await mount()
    await vi.waitFor(() => expect(wrapper.text()).toBe(''))
  })

  it('says an outage, and asks again on Retry', async () => {
    down = true
    networks = [network('dwd')]
    const wrapper = await mount()
    await vi.waitFor(() => expect(wrapper.text()).toContain('The networks could not be loaded.'), { timeout: 5000 })
    expect(wrapper.text()).not.toContain('No network')
    down = false
    await wrapper.findAll('button').find(button => button.text() === 'Retry')!.trigger('click')
    await vi.waitFor(() => expect(wrapper.text()).toContain('1 network'), { timeout: 5000 })
  })
})
