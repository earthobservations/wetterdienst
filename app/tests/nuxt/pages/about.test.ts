import { mountSuspended } from '@nuxt/test-utils/runtime'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import AboutPage from '~/pages/about.vue'

describe('about Page', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn()
  })

  it('renders the page', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(AboutPage)
    expect(wrapper.exists()).toBe(true)
  })

  it('describes the project, which the home page used to', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(AboutPage)
    const text = wrapper.text()

    expect(text).toContain('About Wetterdienst')
    expect(text).toContain('MIT')
  })

  it('gives both people the same kind of write-up', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(AboutPage)
    const text = wrapper.text()

    expect(text).toContain('Benjamin Gutzmann')
    expect(text).toContain('Creator and maintainer')
    expect(text).toContain('Hamburg')
    expect(text).toContain('benjamin@eobs.org')

    expect(text).toContain('Andreas Motl')
    expect(text).toContain('Co-maintainer')
    expect(text).toContain('andreas.motl@panodata.org')
    // his part of this project, from the commit record rather than from anywhere else
    expect(text).toContain('continuous integration')
  })

  it('carries the maintainer\'s own account, not a placeholder', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(AboutPage)
    const text = wrapper.text()

    expect(text).toContain('Dresden')
    // the placeholder this replaced was marked with guillemets and shipped with a warning banner
    expect(text).not.toContain('«')
  })

  it('counts the age from the birthday rather than printing a fixed number', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )
    // only Date is faked: faking timers as well would stall the async mount
    vi.useFakeTimers({ toFake: ['Date'] })

    try {
      vi.setSystemTime(new Date('2026-11-27T12:00:00'))
      expect((await mountSuspended(AboutPage)).text()).toContain('32 years old')

      // the day itself counts
      vi.setSystemTime(new Date('2026-11-28T12:00:00'))
      expect((await mountSuspended(AboutPage)).text()).toContain('33 years old')
    }
    finally {
      vi.useRealTimers()
    }
  })

  it('links to the source, the docs and the package', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(AboutPage)
    const html = wrapper.html()

    expect(html).toContain('linkedin.com/in/benjamin-gutzmann')
    expect(html).toContain('mastodon.social/@gutzb3nj')
    // rel="me" is what makes the Mastodon profile able to verify the link back
    expect(html).toMatch(/rel="[^"]*\bme\b[^"]*"/)
    expect(html).toContain('github.com/earthobservations/wetterdienst')
    // the documentation is read in the app (GH-3419): no link leaves for Read the Docs
    expect(html).toContain('href="/docs"')
    expect(html).not.toContain('readthedocs')
    expect(html).toContain('pypi.org/project/wetterdienst')
    expect(html).toContain('CONTRIBUTORS.md')
  })

  // GH-3790: the search of the header leads to a card by its anchor
  it('takes the focus to the heading of the card the address names', async () => {
    vi.mocked(globalThis.fetch).mockResolvedValue(
      new Response(JSON.stringify({}), { status: 200 }),
    )

    const wrapper = await mountSuspended(AboutPage, { attachTo: document.body, route: '/about#about-people' })
    try {
      await vi.waitFor(() => expect(document.activeElement).toBe(wrapper.find('#about-people').element))
      expect(wrapper.find('h2#about-project').exists()).toBe(true)
    }
    finally {
      wrapper.unmount()
    }
  })
})
