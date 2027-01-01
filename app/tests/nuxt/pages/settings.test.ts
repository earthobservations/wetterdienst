import { mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, beforeAll, describe, expect, it, onTestFinished, vi } from 'vitest'
import SettingsPage from '~/components/SettingsBody.vue'
import { useSettings } from '~/composables/useSettings'
import SettingsRoute from '~/pages/settings.vue'

describe('settings Page', () => {
  // The page stays mounted when a test ends and keeps rendering every change the next tests make to
  // the settings (the ones after it are the slower for each page left behind), so a test unmounts
  // what it mounted.
  const mounted: { unmount: () => void }[] = []
  async function mountPage(options?: { attachTo?: HTMLElement, route?: string }) {
    const wrapper = await mountSuspended(SettingsPage, options)
    mounted.push(wrapper)
    return wrapper
  }

  // The first mount of the file loads the page's lazy parts: about a second on a quiet machine,
  // several times that under load, inside the 5 s of the first test. Pay it in a hook, where it is
  // no part of what a test measures.
  beforeAll(async () => {
    const wrapper = await mountSuspended(SettingsPage)
    wrapper.unmount()
  }, 30_000)

  // useSettings() is backed by a module-level singleton (localStorage-backed),
  // so mutations in one test would otherwise leak into the next. It needs no page to be reset.
  afterEach(() => {
    for (const wrapper of mounted.splice(0))
      wrapper.unmount()
    useSettings().reset()
  })

  it('renders the page', async () => {
    const wrapper = await mountPage()
    expect(wrapper.exists()).toBe(true)
  })

  // the page is the heading and the place of the settings, which are the browser's alone (GH-4668): the server sends the heading
  it('displays the settings heading, and the settings once the browser has the page', async () => {
    const wrapper = await mountSuspended(SettingsRoute)
    onTestFinished(() => wrapper.unmount())
    expect(wrapper.get('h1').text()).toBe('Settings')
    await vi.waitFor(() => expect(wrapper.text()).toContain('Appearance'))
  })

  it('displays language, appearance and units sections', async () => {
    const wrapper = await mountPage()
    const text = wrapper.text()

    expect(text).toContain('Language')
    expect(text).toContain('Appearance')
    expect(text).toContain('Units')
  })

  it('shows friendly labels and convert units toggles', async () => {
    const wrapper = await mountPage()
    const text = wrapper.text()

    expect(text).toContain('Plain-language labels')
    expect(text).toContain('Convert units')
  })

  it('hides the unit selectors when convertUnits is disabled', async () => {
    const wrapper = await mountPage()
    const vm = wrapper.vm as any
    vm.settings.convertUnits = false
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).not.toContain('Temperature')
  })

  it('shows the unit selectors when convertUnits is enabled', async () => {
    const wrapper = await mountPage()
    const vm = wrapper.vm as any
    vm.settings.convertUnits = true
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).toContain('Temperature')
    expect(wrapper.text()).toContain('Wind speed')
  })

  it('resets settings to defaults when reset is called', async () => {
    const wrapper = await mountPage()
    const vm = wrapper.vm as any

    vm.settings.friendlyLabels = false
    await wrapper.vm.$nextTick()
    expect(vm.settings.friendlyLabels).toBe(false)

    vm.reset()
    await wrapper.vm.$nextTick()

    expect(vm.settings.friendlyLabels).toBe(true)
  })

  it('clicking a theme button switches the color mode', async () => {
    const wrapper = await mountPage({ attachTo: document.body })
    const vm = wrapper.vm as any

    const darkButton = wrapper.findAll('button').find(b => b.text() === 'Dark')
    await darkButton!.trigger('click')
    await wrapper.vm.$nextTick()
    expect(vm.colorMode.preference).toBe('dark')

    const lightButton = wrapper.findAll('button').find(b => b.text() === 'Light')
    await lightButton!.trigger('click')
    await wrapper.vm.$nextTick()
    expect(vm.colorMode.preference).toBe('light')
  })

  it('tells which theme is chosen: aria-pressed is true on that button alone, in a group named Appearance (GH-3969)', async () => {
    const wrapper = await mountPage({ attachTo: document.body })
    const vm = wrapper.vm as any
    const group = wrapper.find('[role="group"][aria-label="Appearance"]')
    expect(group.exists()).toBe(true)
    const pressed = () => Object.fromEntries(group.findAll('button').map(button => [button.text(), button.attributes('aria-pressed')]))
    expect(Object.keys(pressed())).toEqual(['System', 'Light', 'Dark'])

    for (const [preference, label] of [['system', 'System'], ['light', 'Light'], ['dark', 'Dark']] as const) {
      vm.colorMode.preference = preference
      await wrapper.vm.$nextTick()
      expect(pressed(), preference).toEqual({ System: 'false', Light: 'false', Dark: 'false', [label]: 'true' })
    }

    // pressing a button moves the state with it
    await group.findAll('button').find(button => button.text() === 'Light')!.trigger('click')
    await wrapper.vm.$nextTick()
    expect(pressed()).toEqual({ System: 'false', Light: 'true', Dark: 'false' })
  })

  it('clicking the friendly-labels switch toggles the setting', async () => {
    const wrapper = await mountPage({ attachTo: document.body })
    const vm = wrapper.vm as any
    expect(vm.settings.friendlyLabels).toBe(true)

    const friendlyLabelsSwitch = wrapper.findAllComponents({ name: 'USwitch' })[0]!
    await friendlyLabelsSwitch.find('button[role="switch"]').trigger('click')
    await wrapper.vm.$nextTick()

    expect(vm.settings.friendlyLabels).toBe(false)
  })

  it('clicking Reset restores the defaults of a toggled switch', async () => {
    const wrapper = await mountPage({ attachTo: document.body })
    const vm = wrapper.vm as any

    const friendlyLabelsSwitch = wrapper.findAllComponents({ name: 'USwitch' })[0]!
    await friendlyLabelsSwitch.find('button[role="switch"]').trigger('click')
    await wrapper.vm.$nextTick()
    expect(vm.settings.friendlyLabels).toBe(false)

    const resetButton = wrapper.findAll('button').find(b => b.text().includes('Reset to defaults'))
    await resetButton!.trigger('click')
    await wrapper.vm.$nextTick()

    expect(vm.settings.friendlyLabels).toBe(true)
  })

  // the phone bar's tools (GH-3846)
  it('has the chooser of the phone bar\'s tools, a card the Menu\'s sheet links to (`#bar`)', async () => {
    const wrapper = await mountPage()
    const card = wrapper.find('#bar')
    expect(card.exists()).toBe(true)
    expect(card.find('h2').text()).toBe('Arrange tools')
    expect(card.find('[data-testid="bar-chooser"]').exists()).toBe(true)
  })

  it('takes the focus to the heading of the chooser when it is opened by the link to `#bar`', async () => {
    const wrapper = await mountPage({ attachTo: document.body, route: '/settings#bar' })
    await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('#bar h2').element))
  })

  it('leaves the focus alone on the page without the link', async () => {
    const wrapper = await mountPage({ attachTo: document.body, route: '/settings' })
    await wrapper.vm.$nextTick()
    expect(document.activeElement).not.toBe(wrapper.find('#bar h2').element)
  })

  it('puts the phone bar back with the rest when the settings are reset', async () => {
    const wrapper = await mountPage()
    const vm = wrapper.vm as any
    vm.settings.tabBar = ['history', 'forecast', 'explorer', 'stripes', 'radar', 'map', 'kostra', 'query']
    await wrapper.vm.$nextTick()
    vm.reset()
    await wrapper.vm.$nextTick()
    expect(vm.settings.tabBar).toEqual(['forecast', 'explorer', 'stripes', 'radar', 'climate', 'compare', 'history', 'map', 'kostra', 'query'])
  })

  it('takes the focus to the heading when the address changes to `#bar` on the page it is already on', async () => {
    const wrapper = await mountPage({ attachTo: document.body, route: '/settings' })
    await wrapper.vm.$nextTick()
    expect(document.activeElement).not.toBe(wrapper.find('#bar h2').element)
    await useRouter().push('/settings#bar')
    await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('#bar h2').element))
  })

  // GH-3790: the search of the header leads to a setting by its anchor
  it('takes the focus to the setting the address names (`#settings-friendly-labels`)', async () => {
    const wrapper = await mountPage({ attachTo: document.body, route: '/settings#settings-friendly-labels' })
    await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('#settings-friendly-labels').element))
  })

  it('takes the focus to the row of a unit the address names, where the unit choices are shown', async () => {
    useSettings().settings.value.convertUnits = true
    const wrapper = await mountPage({ attachTo: document.body, route: '/settings#settings-unit-speed' })
    await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('#settings-unit-speed').element))
  })

  it('takes the focus to the switch that shows the unit rows where they are not shown: a link to one of them leads there', async () => {
    useSettings().settings.value.convertUnits = false
    const wrapper = await mountPage({ attachTo: document.body, route: '/settings#settings-unit-speed' })
    expect(wrapper.find('#settings-unit-speed').exists()).toBe(false)
    await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('#settings-convert-units').element))
  })

  // GH-3790: the lists of stations the search of the header finds a station by name in
  describe('the stations in the search', () => {
    const box = (wrapper: Awaited<ReturnType<typeof mountPage>>, list: string) => wrapper.find(`[data-testid="search-stations-${list}"]`)

    it('is a group of three checkboxes named by their lists, with the forecast\'s points and GHCN daily on and DWD\'s measuring stations off', async () => {
      const wrapper = await mountPage()
      const group = wrapper.find('fieldset[aria-describedby="settings-search-stations-hint"]')
      expect(group.exists()).toBe(true)
      expect(group.find('legend').text()).toBe('Stations in the search')
      expect(wrapper.find('#settings-search-stations-hint').text()).toContain('WMO, WIGOS or ICAO id')
      const labels = group.findAll('label').map(label => label.text())
      expect(labels).toEqual(['Forecast stations', 'DWD measurements', 'NOAA GHCN daily'])
      expect(group.findAll('[role="checkbox"]').map(checkbox => checkbox.attributes('aria-checked'))).toEqual(['true', 'false', 'true'])
      expect(useSettings().settings.value.searchStations).toEqual({ forecast: true, measured: false, ghcn: true })
    })

    it('keeps what is chosen in the settings, and gives the defaults back on Reset', async () => {
      const wrapper = await mountPage()
      await box(wrapper, 'measured').trigger('click')
      await box(wrapper, 'forecast').trigger('click')
      expect(useSettings().settings.value.searchStations).toEqual({ forecast: false, measured: true, ghcn: true })
      useSettings().reset()
      expect(useSettings().settings.value.searchStations).toEqual({ forecast: true, measured: false, ghcn: true })
    })

    it('takes the focus to its heading when the address names it (`#settings-search-stations`), which the search finds it by', async () => {
      const wrapper = await mountPage({ attachTo: document.body, route: '/settings#settings-search-stations' })
      await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('#settings-search-stations').element))
    })
  })
})
