import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtData, useRouter } from '#imports'
import GlossaryPage from '~/pages/glossary.vue'
import { glossaryAnswer } from '../fixtures/coverage'

// the page reads the vocabulary through `useFetch`, which goes via `$fetch` rather than the global
// one, so the endpoint is registered instead of the fetch being stubbed
const entries = [
  {
    name: 'temperature_air_mean_2m',
    unit_type: 'temperature',
    unit: 'degree_celsius',
    unit_symbol: '°C',
    description: 'Temperature of the air two metres above the ground.',
  },
  {
    name: 'sunshine_duration',
    unit_type: 'time',
    unit: 'second',
    unit_symbol: 's',
    description: 'Length of time during which the direct solar irradiance exceeded 120 W/m² (WMO\'s threshold).',
  },
]

// registered once: re-registering the same path in a later test does not replace the handler
let served: typeof entries = entries
let hangs = false
registerEndpoint('/api/glossary', () => hangs ? new Promise(() => {}) : glossaryAnswer(served))

// The page no longer awaits `/api/glossary` in setup -- awaiting suspended the whole route and
// made its own loading state unreachable -- so mountSuspended() returns while the request is still
// out. Every assertion here is about what the answer renders, so wait for it.
async function mountGlossary(route?: string) {
  const wrapper = await mountSuspended(GlossaryPage, route ? { route } : {})
  await vi.waitFor(() => expect((wrapper.vm as any).pending).toBe(false), { timeout: 5000 })
  return wrapper
}

describe('glossary Page', () => {
  it('renders the page', async () => {
    served = entries
    const wrapper = await mountGlossary()
    expect(wrapper.exists()).toBe(true)
  })

  it('links to the page of the documentation about the parameters, in the app', async () => {
    served = entries
    const wrapper = await mountGlossary()
    const link = wrapper.find('[data-testid="docs-link"]')

    expect(link.attributes('href')).toBe('/docs/data/parameters')
    expect(link.attributes('target')).toBeUndefined()
    expect(link.text()).toBe('Glossary in the documentation')
  })

  it('says that the request failed, without the browser\'s words for it, where the glossary never comes (GH-5079)', async () => {
    clearNuxtData()
    hangs = true
    const deadline = new AbortController()
    const spy = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(deadline.signal)
    onTestFinished(() => spy.mockRestore())
    onTestFinished(() => {
      hangs = false
      clearNuxtData()
    })
    const wrapper = await mountSuspended(GlossaryPage)
    deadline.abort(new DOMException('signal timed out', 'TimeoutError'))
    await vi.waitFor(() => expect(wrapper.text()).toContain('Retry'), { timeout: 5000 })
    expect(wrapper.text()).not.toContain('timed out')
  })

  it('displays the glossary heading', async () => {
    served = entries
    const wrapper = await mountGlossary()
    expect(wrapper.text()).toContain('Glossary')
  })

  it('shows each parameter with its description and unit', async () => {
    served = entries
    const wrapper = await mountGlossary()
    const text = wrapper.text()

    // the description is what the page exists for -- it comes from the backend, per parameter
    expect(text).toContain('Temperature of the air two metres above the ground.')
    expect(text).toContain('Length of time during which the direct solar irradiance exceeded 120 W/m² (WMO\'s threshold).')
    expect(text).toContain('°C')
    // the raw id stays visible, since that is what a request has to name
    expect(text).toContain('temperature_air_mean_2m')
  })

  it('reports how much of the vocabulary is shown', async () => {
    served = entries
    const wrapper = await mountGlossary()
    expect(wrapper.text()).toContain('2 of 2 parameters')
  })

  it('writes the count in the form of the whole vocabulary, not of the entries shown', async () => {
    // "1 of 2 parameter" while the filter left one of two (GH-2968): the noun follows the total
    clearNuxtData()
    served = entries
    const wrapper = await mountGlossary()
    ;(wrapper.vm as any).search = 'sunshine'
    await vi.waitFor(() => expect(wrapper.text()).toContain('1 of 2 parameters'))
  })

  it('reports a vocabulary of one parameter in the singular', async () => {
    clearNuxtData()
    served = entries.slice(0, 1)
    const wrapper = await mountGlossary()
    expect(wrapper.text()).toContain('1 of 1 parameter')
    expect(wrapper.text()).not.toContain('1 of 1 parameters')
  })

  it('says so when nothing is returned', async () => {
    // `useFetch` caches by url, so the payload from the mounts above would be reused otherwise
    clearNuxtData()
    served = []
    const wrapper = await mountGlossary()
    expect(wrapper.text()).toContain('No parameter matches your search.')
  })

  it('lists parameters by their label, not by the raw id the api orders them by', async () => {
    clearNuxtData()
    // served in id order, which is the opposite of the label order: sunshine_duration labels as
    // "Sunshine duration" and temperature_air_mean_2m as "Mean air temperature (2 m)". Without the
    // sort the page would hand them back in the order received, so this fails.
    served = [...entries].reverse()
    expect(served.map(entry => entry.name)).toEqual(['sunshine_duration', 'temperature_air_mean_2m'])

    const wrapper = await mountGlossary()
    const shown = (wrapper.vm as any).entries.map((entry: { name: string }) => entry.name)
    expect(shown).toEqual(['temperature_air_mean_2m', 'sunshine_duration'])
  })

  // GH-3790: what the search of the header leads to
  it('starts with the search that the address names (`?q=`), which is the "more" of the search of the header', async () => {
    served = entries
    clearNuxtData()
    const wrapper = await mountSuspended(GlossaryPage, { route: '/glossary?q=sunshine' })
    await vi.waitFor(() => expect((wrapper.vm as any).pending).toBe(false), { timeout: 5000 })
    expect((wrapper.find('input').element as HTMLInputElement).value).toBe('sunshine')
    expect((wrapper.vm as any).entries.map((entry: { name: string }) => entry.name)).toEqual(['sunshine_duration'])
  })

  it('filters as the search does: every word, in any order, folded, in the label, the id, the unit or the description', async () => {
    served = entries
    clearNuxtData()
    const wrapper = await mountSuspended(GlossaryPage, { route: '/glossary?q=GROUND%20temperature' })
    await vi.waitFor(() => expect((wrapper.vm as any).pending).toBe(false), { timeout: 5000 })
    const shown = () => (wrapper.vm as any).entries.map((entry: { name: string }) => entry.name)
    expect(shown()).toEqual(['temperature_air_mean_2m'])
    await wrapper.find('input').setValue('duration sunshine')
    expect(shown()).toEqual(['sunshine_duration'])
  })

  it('follows `?q=` while it is open: the "more" of the search of the header, used on the glossary itself', async () => {
    served = entries
    clearNuxtData()
    const wrapper = await mountSuspended(GlossaryPage, { route: '/glossary' })
    await vi.waitFor(() => expect((wrapper.vm as any).pending).toBe(false), { timeout: 5000 })
    expect((wrapper.vm as any).entries).toHaveLength(2)
    await useRouter().push('/glossary?q=sunshine')
    await vi.waitFor(() => expect((wrapper.find('input').element as HTMLInputElement).value).toBe('sunshine'))
    expect((wrapper.vm as any).entries.map((entry: { name: string }) => entry.name)).toEqual(['sunshine_duration'])
    await useRouter().push('/glossary')
    await vi.waitFor(() => expect((wrapper.find('input').element as HTMLInputElement).value).toBe(''))
    expect((wrapper.vm as any).entries).toHaveLength(2)
  })

  it('has an anchor for every entry: its name', async () => {
    served = entries
    clearNuxtData()
    const wrapper = await mountGlossary()
    expect(wrapper.find('[id="sunshine_duration"]').text()).toContain('Length of time')
    expect(wrapper.find('[id="temperature_air_mean_2m"]').exists()).toBe(true)
  })

  it('takes the reader to the entry the address names, once the list is there, and puts the focus on it', async () => {
    served = entries
    clearNuxtData()
    const wrapper = await mountSuspended(GlossaryPage, { route: '/glossary#sunshine_duration', attachTo: document.body })
    try {
      await vi.waitFor(() => expect(document.activeElement?.id).toBe('sunshine_duration'), { timeout: 5000 })
    }
    finally {
      wrapper.unmount()
    }
  })

  it('shows an entry that the address names where the search the address also names hides it', async () => {
    served = entries
    clearNuxtData()
    const wrapper = await mountSuspended(GlossaryPage, { route: '/glossary?q=temperature#sunshine_duration', attachTo: document.body })
    try {
      await vi.waitFor(() => expect(document.activeElement?.id).toBe('sunshine_duration'), { timeout: 5000 })
      expect((wrapper.find('input').element as HTMLInputElement).value).toBe('')
    }
    finally {
      wrapper.unmount()
    }
  })

  // last, because it serves a third entry and the `useFetch` cache is shared across these mounts
  it('names the quantity filter in the ui language, not the backend id', async () => {
    // the options were built with `type.replace(/_/g, ' ')`, so every locale read the raw english
    // id -- "energy per area", "wind scale" -- while translations for them already existed
    clearNuxtData()
    served = [...entries, {
      name: 'radiation_global',
      unit_type: 'energy_per_area',
      unit: 'joule_per_square_centimeter',
      unit_symbol: 'J/cm²',
      description: 'Global radiation.',
    }]
    const wrapper = await mountGlossary()
    // the options live in a popover that is not rendered until the select opens, so what the select
    // is handed is what gets checked
    const labels = ((wrapper.vm as any).unitTypeItems as { label: string }[]).map(item => item.label)
    expect(labels).toContain('Energy per area')
    expect(labels).not.toContain('energy per area')
    expect(labels).toContain('Temperature')
  })
})

describe('glossary Page, the networks of a parameter (GH-4875)', () => {
  const buttons = (wrapper: Awaited<ReturnType<typeof mountGlossary>>) => wrapper.findAll('[data-testid="glossary-networks-toggle"]')

  it('keeps the opened parameter in the address, one at a time', async () => {
    clearNuxtData()
    served = entries
    const wrapper = await mountGlossary('/glossary?q=s')
    onTestFinished(() => wrapper.unmount())
    const replace = vi.spyOn(useRouter(), 'replace')
    onTestFinished(() => replace.mockRestore())
    await buttons(wrapper)[0]!.trigger('click')
    await vi.waitFor(() => expect(replace).toHaveBeenLastCalledWith({ query: { q: 's', parameter: 'temperature_air_mean_2m' }, hash: '' }))
    await vi.waitFor(() => expect(wrapper.findAll('[data-testid="glossary-networks"]')).toHaveLength(1), { timeout: 5000 })
    await buttons(wrapper)[0]!.trigger('click')
    await vi.waitFor(() => expect(replace).toHaveBeenLastCalledWith({ query: { q: 's', parameter: undefined }, hash: '' }))
    await vi.waitFor(() => expect(wrapper.findAll('[data-testid="glossary-networks"]')).toHaveLength(0), { timeout: 5000 })
  })

  it('opens the parameter the address names', async () => {
    clearNuxtData()
    served = entries
    const wrapper = await mountGlossary('/glossary?parameter=temperature_air_mean_2m')
    onTestFinished(() => wrapper.unmount())
    expect(wrapper.find('[data-testid="glossary-networks-toggle"][aria-expanded="true"]').text()).toContain('2')
    expect(wrapper.findAll('[data-testid="glossary-networks"]')).toHaveLength(1)
  })
})

describe('glossary Page, search and descriptions (GH-4875)', () => {
  const entry = (name: string, description = '') => ({ name, unit_type: 'temperature', unit: 'degree_celsius', unit_symbol: '°C', description })
  const names = (wrapper: Awaited<ReturnType<typeof mountGlossary>>) => wrapper.findAll('[tabindex="-1"]').map(found => found.attributes('id'))

  it('puts the parameter searched for by its whole name first, and writes a name in backticks as code', async () => {
    clearNuxtData()
    served = [entry('temperature_air_mean_2m_last_24h'), entry('temperature_air_mean_2m', 'Unlike `temperature_air_mean`, at 2 m.')]
    onTestFinished(() => clearNuxtData())
    const wrapper = await mountGlossary()
    onTestFinished(() => wrapper.unmount())
    ;(wrapper.vm as any).search = 'temperature_air_mean_2m'
    await vi.waitFor(() => expect(names(wrapper)).toEqual(['temperature_air_mean_2m', 'temperature_air_mean_2m_last_24h']))
    expect(wrapper.find('#temperature_air_mean_2m code').text()).toBe('temperature_air_mean')
    expect(wrapper.text()).not.toContain('`')
    // the name written otherwise than as it is: with spaces, and the label in other letters
    for (const term of ['Temperature air mean 2m', 'MEAN AIR TEMPERATURE (2 M)']) {
      ;(wrapper.vm as any).search = term
      await vi.waitFor(() => expect(names(wrapper)[0]).toBe('temperature_air_mean_2m'))
    }
  })
})
