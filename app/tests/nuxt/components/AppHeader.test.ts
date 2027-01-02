import { mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { h } from 'vue'
import { UApp } from '#components'
import AppHeader from '~/components/AppHeader.vue'
import { useSettings } from '~/composables/useSettings'
import { useTabBar } from '~/composables/useTabBar'

// The header of the wide layout carries the tools as tabs (GH-3518) in the order the reader chose in the settings
// (GH-3936), the same list as the phone's bar and Menu; every other place that lists the tools keeps its own order.
// CSS shows the tabs from 64 rem, so they are in the markup at every width and this reads them from it.

const mounted: Array<{ unmount: () => void }> = []
async function mountHeader(route = '/') {
  // the header's tooltip and menus need the providers app.vue's <UApp> supplies
  const wrapper = await mountSuspended({ setup: () => () => h(UApp, null, { default: () => h(AppHeader) }) }, { route, attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}
afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  useSettings().reset()
})

type Header = Awaited<ReturnType<typeof mountHeader>>
const tabs = (wrapper: Header) => wrapper.findAll('nav ul a.nav-tab').map(link => link.attributes('href'))

const DEFAULT = ['/meteogram', '/explorer', '/stripes', '/radar', '/climate', '/compare', '/history', '/map', '/kostra', '/query']

describe('the tool tabs of the header', () => {
  it('are in the order of the tools until the reader chooses', async () => {
    expect(tabs(await mountHeader())).toEqual(DEFAULT)
  })

  it('follow the order the reader chose, all ten of them, not only the first four', async () => {
    useTabBar().setOrder(['map', 'climate', 'compare', 'history', 'radar', 'forecast', 'stripes', 'explorer', 'kostra', 'query'])
    const wrapper = await mountHeader()
    expect(tabs(wrapper)).toEqual(['/map', '/climate', '/compare', '/history', '/radar', '/meteogram', '/stripes', '/explorer', '/kostra', '/query'])
    expect(wrapper.findAll('nav ul a.nav-tab .nav-label').map(label => label.text())).toEqual(['Map', 'Climate', 'Compare', 'History', 'Radar', 'Forecast', 'Climate stripes', 'Explorer', 'Heavy rainfall', 'Query'])
  })

  it('follow a change of the order while they are shown, and the reset', async () => {
    const { setOrder, resetOrder } = useTabBar()
    const wrapper = await mountHeader()
    setOrder(['stripes', 'climate', 'compare', 'history', 'explorer', 'forecast', 'radar', 'map', 'kostra'])
    await vi.waitFor(() => expect(tabs(wrapper)).toEqual(['/stripes', '/climate', '/compare', '/history', '/explorer', '/meteogram', '/radar', '/map', '/kostra', '/query']))
    resetOrder()
    await vi.waitFor(() => expect(tabs(wrapper)).toEqual(DEFAULT))
  })

  it('are the default for a stored list that is wrong, no error', async () => {
    useSettings().settings.value.tabBar = ['satellite', 'history'] as string[]
    expect(tabs(await mountHeader())).toEqual(['/history', '/meteogram', '/explorer', '/stripes', '/radar', '/climate', '/compare', '/map', '/kostra', '/query'])
  })

  it('mark the tool of the page one is on, wherever it stands', async () => {
    useTabBar().setOrder(['history', 'radar', 'forecast', 'stripes', 'explorer'])
    const wrapper = await mountHeader('/radar')
    expect(wrapper.findAll('nav ul a[aria-current="page"]').map(link => link.attributes('href'))).toEqual(['/radar'])
  })
})

// The reference's button is marked as the tab of a page is where the page is one of the reference (GH-4511): by the bar under it (`data-current`)
// and by `aria-current="true"`, which a screen reader says, as the phone bar's Menu does.
describe('the reference button', () => {
  const reference = (wrapper: Header) => wrapper.findAll('nav button').find(button => button.text() === 'Reference')!

  it.each(['/providers', '/glossary', '/api', '/docs', '/docs/web-app/map'])('is marked on %s', async (path) => {
    const button = reference(await mountHeader(path))
    expect(button.attributes('data-current')).toBeDefined()
    expect(button.attributes('aria-current')).toBe('true')
  })

  it.each(['/', '/radar', '/map'])('is not marked on %s', async (path) => {
    const button = reference(await mountHeader(path))
    expect(button.attributes('data-current')).toBeUndefined()
    expect(button.attributes('aria-current')).toBeUndefined()
  })
})

// The tabs that do not fit go into the "More" menu (GH-4500). The test's document has no layout, so the widths are given: a tab is 100 px, the
// rest of the row (the line and the reference) 150 px, the "More" button 60 px, with no gap, and the room is what a test sets.
describe('the tabs that do not fit', () => {
  const original = HTMLElement.prototype.getBoundingClientRect
  const originalMatchMedia = window.matchMedia
  let room = 10_000
  /** The window's media queries, as a test sets them: the header's tabs are shown (and measured) from 64 rem */
  const queries = { wide: true }
  const changes: Array<(event: { matches: boolean }) => void> = []
  function stubMedia() {
    window.matchMedia = ((query: string) => ({
      get matches() {
        return /min-width:\s*64rem/.test(query) ? queries.wide : false
      },
      media: query,
      addEventListener: (_type: string, listener: (event: { matches: boolean }) => void) => changes.push(listener),
      removeEventListener: () => {},
      addListener: (listener: (event: { matches: boolean }) => void) => changes.push(listener),
      removeListener: () => {},
      dispatchEvent: () => false,
    })) as unknown as typeof window.matchMedia
  }
  function stubWidths() {
    stubMedia()
    HTMLElement.prototype.getBoundingClientRect = function (this: HTMLElement) {
      const measure = this.dataset?.measure
      const width = this.matches?.('nav.app-nav')
        ? room
        : measure === 'tab' ? 100 : measure === 'list' ? 1000 : measure === 'row' ? 1150 : measure === 'more' ? 60 : 0
      return { width, height: 0, top: 0, left: 0, right: width, bottom: 0, x: 0, y: 0, toJSON: () => ({}) } as DOMRect
    }
  }
  afterEach(() => {
    HTMLElement.prototype.getBoundingClientRect = original
    window.matchMedia = originalMatchMedia
    queries.wide = true
    changes.length = 0
    room = 10_000
  })

  const more = (wrapper: Header) => wrapper.find('[data-testid="nav-more-button"]')
  const inMore = async (wrapper: Header) => {
    await more(wrapper).trigger('click')
    // "My places" has no tab and is at the end of the menu whatever fits (GH-4793): the tools are what is before it
    const keys = wrapper.findAll('[data-testid="nav-more-panel"] li').map(item => item.attributes('data-tool'))
    expect(keys.at(-1)).toBe('places')
    return keys.slice(0, -1)
  }

  it('are measured in a copy of the row that is in the page only where the tabs are (from 64 rem): none of it, and nothing inert, below', async () => {
    stubWidths()
    queries.wide = false
    const phone = await mountHeader()
    expect(phone.find('.nav-measure').exists()).toBe(false)
    expect(phone.findAll('[inert]')).toHaveLength(0)
    phone.unmount()
    mounted.pop()
    queries.wide = true
    const desktop = await mountHeader()
    expect(desktop.find('.nav-measure').exists()).toBe(true)
    expect(desktop.find('.nav-measure').attributes('inert')).toBeDefined()
  })

  it('are measured when the window crosses 64 rem: the copy comes with the width, and the tabs that do not fit are in the menu then', async () => {
    stubWidths()
    room = 900
    queries.wide = false
    const wrapper = await mountHeader()
    expect(wrapper.find('.nav-measure').exists()).toBe(false)
    queries.wide = true
    changes.forEach(call => call({ matches: queries.wide }))
    await vi.waitFor(() => expect(wrapper.find('.nav-measure').exists()).toBe(true))
    await vi.waitFor(() => expect(more(wrapper).exists()).toBe(true))
    expect(tabs(wrapper)).toEqual(DEFAULT.slice(0, 6))
    // and goes with it
    queries.wide = false
    changes.forEach(call => call({ matches: queries.wide }))
    await vi.waitFor(() => expect(wrapper.find('.nav-measure').exists()).toBe(false))
    expect(wrapper.findAll('[inert]')).toHaveLength(0)
  })

  it('are all in the row where the room holds them and the More button, which then holds "My places" alone (GH-4793)', async () => {
    stubWidths()
    room = 1210
    const wrapper = await mountHeader()
    expect(tabs(wrapper)).toEqual(DEFAULT)
    expect(await inMore(wrapper)).toEqual([])
    expect(wrapper.find('[data-testid="nav-more-panel"] a').attributes('href')).toBe('/places')
    // the button takes room of its own: a pixel short of it, the last tab goes into the menu
    room = 1209
    expect(tabs(await mountHeader())).toEqual(DEFAULT.slice(0, 9))
  })

  it('mark the More button on "My places", and its link in the menu; the header\'s star is for a phone (hidden from 64 rem)', async () => {
    stubWidths()
    room = 900
    const wrapper = await mountHeader('/places')
    expect(more(wrapper).attributes('aria-current')).toBe('true')
    await more(wrapper).trigger('click')
    expect(wrapper.find('[data-testid="nav-more-panel"] a[href="/places"]').attributes('aria-current')).toBe('page')
    const star = wrapper.find('[data-testid="header-places"]')
    expect(star.attributes('href')).toBe('/places')
    expect(star.attributes('aria-current')).toBe('page')
    expect(star.classes()).toContain('lg:hidden')
  })

  it('go from the end into the More menu, which is after the last tab that stays, and each is a link in it', async () => {
    stubWidths()
    // ten tabs and the button miss by a pixel: nine are left with the button
    room = 1209
    const wrapper = await mountHeader()
    expect(tabs(wrapper)).toEqual(DEFAULT.slice(0, 9))
    expect(more(wrapper).exists()).toBe(true)
    room = 900
    const narrower = await mountHeader()
    expect(tabs(narrower)).toEqual(DEFAULT.slice(0, 6))
    expect(await inMore(narrower)).toEqual(['history', 'map', 'kostra', 'query'])
    expect(narrower.findAll('[data-testid="nav-more-panel"] a').map(link => link.attributes('href'))).toEqual(['/history', '/map', '/kostra', '/query', '/places'])
  })

  it('keep every tool one click away, whatever the room: the tabs and the menu are the ten, in the order the reader chose', async () => {
    stubWidths()
    useTabBar().setOrder(['kostra', 'climate', 'compare', 'history', 'map', 'forecast', 'explorer', 'stripes', 'radar'])
    for (const width of [1150, 900, 600, 400, 200, 0]) {
      room = width
      const wrapper = await mountHeader()
      const kept = tabs(wrapper)
      const menu = more(wrapper).exists() ? await inMore(wrapper) : []
      expect(kept.length + menu.length, `${width} px`).toBe(10)
      expect([...kept, ...menu.map(key => `/${key === 'forecast' ? 'meteogram' : key}`)], `${width} px`).toEqual(['/kostra', '/climate', '/compare', '/history', '/map', '/meteogram', '/explorer', '/stripes', '/radar', '/query'])
      wrapper.unmount()
      mounted.pop()
    }
  })

  it('mark the More button as the tab of the page is marked where the page is a tool that is in it, and only then', async () => {
    stubWidths()
    room = 900
    const inside = await mountHeader('/kostra')
    expect(more(inside).attributes('data-current')).toBeDefined()
    // a screen reader hears it too, as it does of the phone bar's Menu (GH-4511)
    expect(more(inside).attributes('aria-current')).toBe('true')
    // the tabs that are in the row are not marked: the page is not theirs
    expect(inside.findAll('nav ul a[aria-current="page"]')).toHaveLength(0)
    const outside = await mountHeader('/radar')
    expect(more(outside).attributes('data-current')).toBeUndefined()
    expect(more(outside).attributes('aria-current')).toBeUndefined()
    expect(outside.findAll('nav ul a[aria-current="page"]').map(link => link.attributes('href'))).toEqual(['/radar'])
  })

  it('marks the tool of the page in the menu too, with the same marking as the tabs\' links', async () => {
    stubWidths()
    room = 900
    const wrapper = await mountHeader('/kostra')
    await more(wrapper).trigger('click')
    expect(wrapper.find('[data-testid="nav-more-panel"] a[href="/kostra"]').attributes('aria-current')).toBe('page')
    expect(wrapper.find('[data-testid="nav-more-panel"] a[href="/map"]').attributes('aria-current')).toBeUndefined()
  })

  // the focus is not lost where a resize makes every tab fit while the More menu is open (GH-4500): it goes to the tab that takes the place. The test's
  // document has no resize observer, so one is given that a test can tell the window has been resized.
  describe('and the focus', () => {
    const resizes: Array<() => void> = []
    const resize = (width: number) => {
      room = width
      resizes.forEach(call => call())
    }
    beforeEach(() => {
      resizes.length = 0
      vi.stubGlobal('ResizeObserver', class {
        constructor(callback: () => void) {
          resizes.push(callback)
        }

        observe() {}
        unobserve() {}
        disconnect() {}
      })
    })
    afterEach(() => {
      vi.unstubAllGlobals()
    })

    it('stays on the More button, where every tab fits after a resize: the button stays for "My places"', async () => {
      stubWidths()
      room = 900
      const wrapper = await mountHeader()
      ;(more(wrapper).element as HTMLElement).focus()
      expect(document.activeElement).toBe(more(wrapper).element)
      resize(10_000)
      await vi.waitFor(() => expect(wrapper.findAll('nav ul a.nav-tab')).toHaveLength(10))
      expect(document.activeElement).toBe(more(wrapper).element)
    })

    it('goes to the tab of the item it was on, where that tool now fits', async () => {
      stubWidths()
      room = 900
      const wrapper = await mountHeader()
      await more(wrapper).trigger('click')
      ;(wrapper.find('[data-testid="nav-more-panel"] a[href="/kostra"]').element as HTMLElement).focus()
      // eight tabs and the button: the map is a tab now, the heavy rainfall is still in the menu
      resize(1020)
      await vi.waitFor(() => expect(wrapper.findAll('nav ul a.nav-tab')).toHaveLength(8))
      // the item the focus was on is still in the menu: nothing is moved
      expect(more(wrapper).exists()).toBe(true)
      resize(10_000)
      await vi.waitFor(() => expect(wrapper.findAll('nav ul a.nav-tab')).toHaveLength(10))
      await vi.waitFor(() => expect((document.activeElement as HTMLElement | null)?.getAttribute('href')).toBe('/kostra'))
    })

    it('leaves the focus on the More button where some tabs are still in the menu', async () => {
      stubWidths()
      room = 900
      const wrapper = await mountHeader()
      ;(more(wrapper).element as HTMLElement).focus()
      resize(1020)
      await vi.waitFor(() => expect(wrapper.findAll('nav ul a.nav-tab')).toHaveLength(8))
      expect(more(wrapper).exists()).toBe(true)
      expect(document.activeElement).toBe(more(wrapper).element)
    })
  })
})
