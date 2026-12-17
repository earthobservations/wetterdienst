import { mockNuxtImport, mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, nextTick, ref } from 'vue'
import { ShareView } from '#components'
import { provideShareAddition } from '~/composables/useShareView'

// The Share control of a tool (GH-4786): the link of the view as the address holds it, the device's share sheet where there is one, and the picture of the
// view where the tool has one. One thing to do is a button that does it; more is a list.

const { toastAdd } = vi.hoisted(() => ({ toastAdd: vi.fn() }))
const { toastRemove } = vi.hoisted(() => ({ toastRemove: vi.fn() }))
mockNuxtImport('useToast', () => () => ({ add: toastAdd, clear: vi.fn(), remove: toastRemove }))

const writes: string[] = []
let clipboardFails = false
const originalClipboard = Object.getOwnPropertyDescriptor(navigator, 'clipboard')
const originalShare = Object.getOwnPropertyDescriptor(navigator, 'share')
const mounted: Array<{ unmount: () => void }> = []

beforeEach(() => {
  writes.length = 0
  clipboardFails = false
  toastAdd.mockReset()
  toastRemove.mockClear()
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: {
      writeText: async (text: string) => {
        if (clipboardFails)
          throw new Error('denied')
        writes.push(text)
      },
    },
  })
})
afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  if (originalClipboard)
    Object.defineProperty(navigator, 'clipboard', originalClipboard)
  else
    delete (navigator as any).clipboard
  if (originalShare)
    Object.defineProperty(navigator, 'share', originalShare)
  else
    delete (navigator as any).share
})

async function mountShare(route: string, props: Record<string, unknown> = {}) {
  const wrapper = await mountSuspended(ShareView, { route, props, attachTo: document.body })
  mounted.push(wrapper)
  return wrapper
}

const origin = () => window.location.origin
const menuItems = () => [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')]
async function openMenu(wrapper: Awaited<ReturnType<typeof mountShare>>) {
  await wrapper.find('button[aria-haspopup="menu"]').trigger('keydown', { key: 'Enter' })
  await vi.waitFor(() => expect(menuItems().length).toBeGreaterThan(0))
  return menuItems()
}

describe('a tool with no picture', () => {
  it('is one button that copies the address as it is, and says so', async () => {
    const wrapper = await mountShare('/explorer?provider=dwd&network=observation&stations=00011')
    const button = wrapper.get('[data-testid="share-button"]')
    expect(button.text()).toBe('Share')
    expect(button.attributes('aria-haspopup')).toBeUndefined()
    await button.trigger('click')
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/explorer?provider=dwd&network=observation&stations=00011`]))
    expect(toastAdd).toHaveBeenCalledWith({ title: 'Link copied', description: 'It opens this page with the choices the address holds.', color: 'success' })
  })

  it('shows the address where the clipboard refuses, so that it can be copied by hand', async () => {
    clipboardFails = true
    const wrapper = await mountShare('/explorer?stations=00011')
    await wrapper.get('[data-testid="share-button"]').trigger('click')
    await vi.waitFor(() => expect(toastAdd).toHaveBeenCalledWith(expect.objectContaining({ title: 'The link could not be copied', color: 'error', duration: 0 })))
    // the address is a text that can be selected, and a press on it is not the toast's swipe
    const description = toastAdd.mock.calls[0]![0].description
    expect(description.children).toBe(`${origin()}/explorer?stations=00011`)
    expect(description.props.class).toContain('select-text')
    const stop = vi.fn()
    description.props.onPointerdown({ stopPropagation: stop })
    expect(stop).toHaveBeenCalled()
  })

  it('takes the toast that shows an address back when its page is left or the position it holds is forgotten', async () => {
    clipboardFails = true
    toastAdd.mockReturnValue({ id: 'failed' })
    let position = true
    const Tool = defineComponent({
      setup() {
        provideShareAddition({ query: () => ({ lat: '50.73', lon: '13.75' }), ownPosition: () => position })
        return () => null
      },
    })
    const share = await mountShare('/kostra')
    mounted.push(await mountSuspended(Tool, { route: '/kostra' }))
    await share.get('[data-testid="share-button"]').trigger('click')
    await vi.waitFor(() => expect(toastAdd).toHaveBeenCalledTimes(1))
    expect(toastRemove).not.toHaveBeenCalled()
    await useRouter().replace({ path: '/explorer' })
    await vi.waitFor(() => expect(toastRemove).toHaveBeenCalledWith('failed'))
    position = false
  })

  it('is the icon alone, named, beside the ⓘ of a phone', async () => {
    const wrapper = await mountShare('/explorer', { icon: true })
    const button = wrapper.get('[data-testid="share-button"]')
    expect(button.text()).toBe('')
    expect(button.attributes('aria-label')).toBe('Share')
    expect(button.classes()).toContain('page-info')
  })

  it('reads the address at the press: a view that changed since is the link', async () => {
    const wrapper = await mountShare('/history?stations=00011')
    await useRouter().replace({ query: { stations: '00044', sections: 'name' } })
    await wrapper.get('[data-testid="share-button"]').trigger('click')
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/history?stations=00044&sections=name`]))
  })
})

describe('where the device has a share sheet', () => {
  const matchMedia = window.matchMedia
  afterEach(() => {
    window.matchMedia = matchMedia
  })
  /** A window whose primary pointer is a finger, or a mouse */
  function pointer(coarse: boolean) {
    window.matchMedia = ((query: string) => ({
      matches: query === '(pointer: coarse)' && coarse,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
    })) as unknown as typeof window.matchMedia
  }

  it('is one button that opens it on a touch screen, with the title of the page and the link, for a tool with no picture', async () => {
    pointer(true)
    const share = vi.fn(async () => {})
    Object.defineProperty(navigator, 'share', { configurable: true, value: share })
    const wrapper = await mountShare('/explorer?stations=00011')
    await vi.waitFor(() => expect(wrapper.get('[data-testid="share-button"]').attributes('aria-haspopup')).toBeUndefined())
    await wrapper.get('[data-testid="share-button"]').trigger('click')
    await vi.waitFor(() => expect(share).toHaveBeenCalledWith({ title: document.title, url: `${origin()}/explorer?stations=00011` }))
    expect(writes).toEqual([])
  })

  it('is a list of the link and the sheet with a mouse, so that the link is the first thing it does', async () => {
    pointer(false)
    const share = vi.fn(async () => {})
    Object.defineProperty(navigator, 'share', { configurable: true, value: share })
    const wrapper = await mountShare('/explorer?stations=00011')
    await vi.waitFor(() => expect(wrapper.get('[data-testid="share-button"]').attributes('aria-haspopup')).toBe('menu'))
    const items = await openMenu(wrapper)
    expect(items.map(item => item.textContent?.trim())).toEqual(['Copy link', 'Share…'])
    items[1]!.click()
    await vi.waitFor(() => expect(share).toHaveBeenCalledWith({ title: document.title, url: `${origin()}/explorer?stations=00011` }))
  })

  it('takes a closed sheet for no failure, and any other refusal for a reason to copy the link', async () => {
    pointer(true)
    const share = vi.fn(async () => {
      throw new DOMException('closed', 'AbortError')
    })
    Object.defineProperty(navigator, 'share', { configurable: true, value: share })
    const wrapper = await mountShare('/explorer?stations=00011')
    await wrapper.get('[data-testid="share-button"]').trigger('click')
    await vi.waitFor(() => expect(share).toHaveBeenCalledTimes(1))
    await nextTick()
    expect(writes).toEqual([])
    expect(toastAdd).not.toHaveBeenCalled()
    // a press while a sheet is open is refused by the browser: no link on the clipboard under the sheet
    share.mockImplementation(async () => {
      throw new DOMException('open', 'InvalidStateError')
    })
    await wrapper.get('[data-testid="share-button"]').trigger('click')
    await vi.waitFor(() => expect(share).toHaveBeenCalledTimes(2))
    await nextTick()
    expect(writes).toEqual([])
    share.mockImplementation(async () => {
      throw new DOMException('not allowed', 'NotAllowedError')
    })
    await wrapper.get('[data-testid="share-button"]').trigger('click')
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/explorer?stations=00011`]))
  })
})

describe('a tool with a picture', () => {
  /** The tool whose picture is on the screen, or not yet (`drawn`) */
  const drawn = ref(true)
  const Tool = defineComponent({
    setup() {
      provideShareAddition({ imageShown: () => drawn.value })
      return () => null
    },
  })
  async function mountWithTool(route: string, props: Record<string, unknown> = {}) {
    const share = await mountShare(route, props)
    mounted.push(await mountSuspended(Tool, { route }))
    return share
  }
  beforeEach(() => {
    drawn.value = true
  })

  it('is a list of the link and the picture of the stripes once they are drawn', async () => {
    const wrapper = await mountWithTool('/stripes?kind=precipitation&station=02290&start_year=1900')
    const button = wrapper.get('[data-testid="share-button"]')
    expect(button.attributes('aria-haspopup')).toBe('menu')
    const items = await openMenu(wrapper)
    expect(items.map(item => item.textContent?.trim())).toEqual(['Copy link', 'Copy image address'])
    items[1]!.click()
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/stripes.svg?station=02290&kind=precipitation&start_year=1900`]))
    expect(toastAdd).toHaveBeenCalledWith(expect.objectContaining({ title: 'Image address copied', color: 'success' }))
  })

  it('does not offer the picture before there is one on the screen: with no station, or a station that is not drawn (the route would answer an error picture)', async () => {
    drawn.value = false
    const wrapper = await mountWithTool('/stripes?station=02290')
    // still a list, so that the control does not change under a reader\'s focus when the picture comes
    expect(wrapper.get('[data-testid="share-button"]').attributes('aria-haspopup')).toBe('menu')
    const items = await openMenu(wrapper)
    expect(items.map(item => item.textContent?.trim())).toEqual(['Copy link'])
    items[0]!.click()
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/stripes?station=02290`]))
  })

  it('does not offer the picture of a tool that registered no picture at all', async () => {
    const wrapper = await mountShare('/meteogram?station=10147')
    const items = await openMenu(wrapper)
    expect(items.map(item => item.textContent?.trim())).toEqual(['Copy link'])
  })

  it('has the share sheet in the list too, between the two', async () => {
    Object.defineProperty(navigator, 'share', { configurable: true, value: vi.fn(async () => {}) })
    const wrapper = await mountWithTool('/meteogram?station=10147&horizon=72')
    await vi.waitFor(() => expect(wrapper.get('[data-testid="share-button"]').attributes('aria-haspopup')).toBe('menu'))
    await nextTick()
    const items = await openMenu(wrapper)
    expect(items.map(item => item.textContent?.trim())).toEqual(['Copy link', 'Share…', 'Copy image address'])
    items[2]!.click()
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/meteogram.svg?station=10147&hours=72`]))
  })

  it('gives the badge of the map where the warnings are on and a place is in the address (it needs nothing drawn)', async () => {
    const wrapper = await mountShare('/map?warnings=1&lat=53.5500&lon=9.9900')
    const items = await openMenu(wrapper)
    items[1]!.click()
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/warnings.svg?lat=53.5500&lon=9.9900`]))
  })

  it('follows the address as the tool writes it, and offers the picture when the tool draws it', async () => {
    drawn.value = false
    const wrapper = await mountWithTool('/stripes')
    await useRouter().replace({ query: { station: '00433' } })
    expect((await openMenu(wrapper)).map(item => item.textContent?.trim())).toEqual(['Copy link'])
    // the picture comes: the same control, now with the picture of the address as it is
    drawn.value = true
    await vi.waitFor(() => expect(menuItems().map(item => item.textContent?.trim())).toEqual(['Copy link', 'Copy image address']))
    menuItems()[1]!.click()
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/stripes.svg?station=00433`]))
  })
})

describe('what a tool adds to its link', () => {
  /** A tool that registers its addition for as long as it lives */
  const Tool = defineComponent({
    setup() {
      provideShareAddition({ query: () => ({ lat: '50.73', lon: '13.75' }), ownPosition: () => true })
      return () => null
    },
  })

  it('is in the link, and said where it is the reader\'s own position', async () => {
    const share = await mountShare('/kostra')
    const tool = await mountSuspended(Tool, { route: '/kostra' })
    mounted.push(tool)
    await share.get('[data-testid="share-button"]').trigger('click')
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/kostra?lat=50.73&lon=13.75`]))
    expect(toastAdd).toHaveBeenLastCalledWith(expect.objectContaining({ description: 'It opens this page with the choices the address holds and the point of your position.' }))
  })

  it('is gone with the tool: the link of another tool does not hold it', async () => {
    const tool = await mountSuspended(Tool, { route: '/explorer?stations=00011' })
    tool.unmount()
    const share = await mountShare('/explorer?stations=00011')
    await share.get('[data-testid="share-button"]').trigger('click')
    await vi.waitFor(() => expect(writes).toEqual([`${origin()}/explorer?stations=00011`]))
    expect(toastAdd).toHaveBeenLastCalledWith(expect.objectContaining({ description: 'It opens this page with the choices the address holds.' }))
  })

  it('says that the link holds the position before the share sheet opens with it', async () => {
    const order: string[] = []
    toastAdd.mockImplementation(() => order.push('toast'))
    const sheet = vi.fn(async () => {
      order.push('sheet')
    })
    Object.defineProperty(navigator, 'share', { configurable: true, value: sheet })
    const share = await mountShare('/kostra')
    const tool = await mountSuspended(Tool, { route: '/kostra' })
    mounted.push(tool)
    const items = await openMenu(share)
    items[1]!.click()
    await vi.waitFor(() => expect(order).toEqual(['toast', 'sheet']))
    expect(toastAdd).toHaveBeenCalledWith({ title: 'The link holds your position', color: 'info' })
  })
})
