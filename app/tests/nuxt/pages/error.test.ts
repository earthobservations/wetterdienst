import { mockNuxtImport, mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'
import ErrorPage from '~/error.vue'

// `app/error.vue` draws a 404 itself, in the app's language and without a script of its own: Nuxt's page for it
// injects an inline script for its back button, which the Content Security Policy (a nonce per response, no
// `'unsafe-inline'` for scripts) refuses, so the button never appeared (GH-3453). Every other error is Nuxt's own
// page, as before. Where the page is framed by another origin outside the widget it is empty. It once rendered a
// component that Nuxt does not register, which left every 404 a white page.
const framed = vi.hoisted(() => ({ blank: false }))
mockNuxtImport('useFrameBlank', () => () => ref(framed.blank))

// What the pages put into the head, as each `useHead` was given it: the head of the document keeps what an earlier test left (a page that is not unmounted keeps its entry),
// so the language a page sets is read from what it handed over, not from `<html>`
const heads = vi.hoisted(() => ({ inputs: [] as unknown[] }))
mockNuxtImport('useHead', original => (input: unknown, ...rest: unknown[]) => {
  heads.inputs.push(input)
  return (original as (...args: unknown[]) => unknown)(input, ...rest)
})

/** The `lang`s of `<html>` that the head entries given since `from` set */
function languagesSince(from: number): string[] {
  return heads.inputs.slice(from).map(input => (typeof input === 'function' ? input() : input) as { htmlAttrs?: { lang?: string } }).flatMap(entry => entry?.htmlAttrs?.lang ? [entry.htmlAttrs.lang] : [])
}

const notFound = { statusCode: 404, statusMessage: 'Page not found', message: 'Page not found: /nonexistent', url: '/nonexistent', fatal: false, unhandled: false }
const serverError = { statusCode: 500, statusMessage: 'Internal server error', message: 'Something broke', url: '/', fatal: true, unhandled: true }

afterEach(() => {
  vi.restoreAllMocks()
  framed.blank = false
  window.history.replaceState(null, '')
})

describe('the error page', () => {
  it('draws a 404 in the app\'s language, with a link home that needs no script', async () => {
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })

    expect(wrapper.text()).toContain('404')
    expect(wrapper.text()).toContain('Page not found')
    expect(wrapper.text()).toContain('There is no page at this address')
    const home = wrapper.find('a')
    expect(home.attributes('href')).toBe('/')
    expect(home.text()).toBe('Go to the home page')
    // it does not print the path it was asked for
    expect(wrapper.html()).not.toContain('nonexistent')
  })

  it('draws a 404 in German where the app is', async () => {
    const SetLocale = defineComponent({
      setup() {
        const { setLocale } = useI18n()
        return { setLocale }
      },
      render: () => h('div'),
    })
    const harness = await mountSuspended(SetLocale)
    await (harness.vm as any).setLocale('de')
    await nextTick()
    try {
      const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })

      expect(wrapper.text()).toContain('Seite nicht gefunden')
      expect(wrapper.find('a').text()).toBe('Zur Startseite')
    }
    finally {
      await (harness.vm as any).setLocale('en')
    }
  })

  it('sets the language of the text on <html>, `nds` for the Low German of `de-hh`, not the app\'s code of the locale (GH-4724)', async () => {
    const SetLocale = defineComponent({
      setup() {
        const { setLocale } = useI18n()
        return { setLocale }
      },
      render: () => h('div'),
    })
    const harness = await mountSuspended(SetLocale)
    try {
      for (const [code, tag] of [['de', 'de'], ['de-hh', 'nds'], ['en', 'en']] as const) {
        await (harness.vm as any).setLocale(code)
        await nextTick()
        const page = await mountSuspended(ErrorPage, { props: { error: notFound as never } })
        try {
          await vi.waitFor(() => expect(document.documentElement.lang, code).toBe(tag))
        }
        finally {
          // the head entry of a page goes with the page
          page.unmount()
        }
      }
    }
    finally {
      harness.unmount()
      await (harness.vm as any).setLocale('en')
    }
  })

  // `app.vue` sets `<html lang>` and is replaced by this page, so a 500 or a 503 needs one as much as the 404 does (GH-4730): Nuxt's page is in English, whatever the pick
  it.each([500, 503])('sets the language of the text on <html> for a %i as well, which is English: Nuxt\'s page is, whatever the pick', async (statusCode) => {
    const SetLocale = defineComponent({
      setup() {
        const { setLocale } = useI18n()
        return { setLocale }
      },
      render: () => h('div'),
    })
    const harness = await mountSuspended(SetLocale)
    try {
      await (harness.vm as any).setLocale('de-hh')
      await nextTick()
      const from = heads.inputs.length
      const page = await mountSuspended(ErrorPage, { props: { error: { ...serverError, statusCode } as never } })
      try {
        expect(languagesSince(from)).toEqual(['en'])
        // and not the pick's: the 404 of the same pick has it
        const fromNotFound = heads.inputs.length
        const notFoundPage = await mountSuspended(ErrorPage, { props: { error: notFound as never } })
        try {
          expect(languagesSince(fromNotFound)).toEqual(['nds'])
        }
        finally {
          notFoundPage.unmount()
        }
      }
      finally {
        page.unmount()
      }
    }
    finally {
      harness.unmount()
      await (harness.vm as any).setLocale('en')
    }
  })

  it('sets no language on <html> where the page is framed by another origin outside the widget: it draws nothing', async () => {
    framed.blank = true
    const from = heads.inputs.length
    const page = await mountSuspended(ErrorPage, { props: { error: serverError as never } })
    try {
      expect(heads.inputs.length).toBeGreaterThan(from)
      expect(languagesSince(from)).toEqual([])
    }
    finally {
      page.unmount()
    }
  })

  // `app.vue`'s announcer is not drawn while this page replaces it, so a navigation of the app to a 404 would be told to nobody (GH-4731)
  it('has the route announcer of the app in a 404, in the tag of the language of the text, and none where it is blank', async () => {
    const SetLocale = defineComponent({
      setup() {
        const { setLocale } = useI18n()
        return { setLocale }
      },
      render: () => h('div'),
    })
    const harness = await mountSuspended(SetLocale)
    try {
      await (harness.vm as any).setLocale('de-hh')
      await nextTick()
      const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })
      try {
        const root = wrapper.find('.nuxt-route-announcer')
        expect(root.exists()).toBe(true)
        expect(root.attributes('lang')).toBe('nds')
        // beside the page: no element of it carries a language of its own
        expect(wrapper.find('main [lang]').exists()).toBe(false)
        expect(wrapper.find('main').attributes('lang')).toBeUndefined()
        // the title of the page is what it says
        await vi.waitFor(() => expect(wrapper.find('.nuxt-route-announcer [aria-live]').text()).toBe(document.title))
      }
      finally {
        wrapper.unmount()
      }
    }
    finally {
      harness.unmount()
      await (harness.vm as any).setLocale('en')
    }
    framed.blank = true
    for (const error of [notFound, serverError]) {
      const blankPage = await mountSuspended(ErrorPage, { props: { error: error as never } })
      expect(blankPage.find('.nuxt-route-announcer').exists()).toBe(false)
      blankPage.unmount()
    }
  })

  // an error shown by `showError` (a 500, a 503) replaces `app.vue` as the 404 does, so it is announced here as well (GH-4738); Nuxt's page is English and sets its own English title
  it.each([500, 503])('has the route announcer in a %i, in English whatever the pick, saying the title of Nuxt\'s page', async (statusCode) => {
    const SetLocale = defineComponent({
      setup() {
        const { setLocale } = useI18n()
        return { setLocale }
      },
      render: () => h('div'),
    })
    const harness = await mountSuspended(SetLocale)
    try {
      await (harness.vm as any).setLocale('de-hh')
      await nextTick()
      const wrapper = await mountSuspended(ErrorPage, { props: { error: { ...serverError, statusCode, statusMessage: 'Service problem' } as never } })
      try {
        const root = wrapper.find('.nuxt-route-announcer')
        expect(root.exists()).toBe(true)
        expect(root.attributes('lang')).toBe('en')
        // beside the page: no element of it carries a language of its own
        expect(wrapper.find('[lang]:not(.nuxt-route-announcer)').exists()).toBe(false)
        // the page has a title (Nuxt's: status, status text, app name) and the announcer says it
        await vi.waitFor(() => expect(wrapper.find('.nuxt-route-announcer [aria-live]').text()).toBe(`${statusCode} - Service problem | Nuxt`))
        expect(document.title).toBe(`${statusCode} - Service problem | Nuxt`)
      }
      finally {
        wrapper.unmount()
      }
    }
    finally {
      harness.unmount()
      await (harness.vm as any).setLocale('en')
    }
  })

  // the page that is left holds the head while this page replaces it, and its title must not be said under this page's language (GH-4742)
  it.each([404, 500])('says nothing in a %i while the head holds a change that is not rendered, and its title when it has rendered it', async (statusCode) => {
    const state = (useNuxtApp() as unknown as { '~head': { paused: boolean, render?: () => unknown } })['~head']
    const [paused, titleBefore] = [state.paused, document.title]
    document.title = 'Glossar - Wetterdienst'
    // a head that is paused, as in a navigation that has not finished: the entries of the page are pushed and not rendered
    state.paused = true
    const wrapper = await mountSuspended(ErrorPage, { props: { error: { ...serverError, statusCode, statusMessage: 'Service problem' } as never } })
    try {
      await nextTick()
      await nextTick()
      const region = () => wrapper.find('.nuxt-route-announcer [aria-live]')
      expect(region().exists()).toBe(true)
      expect(document.title).toBe('Glossar - Wetterdienst')
      expect(region().text()).toBe('')

      state.paused = false
      state.render?.()
      const title = statusCode === 404 ? 'Page not found - Wetterdienst' : '500 - Service problem | Nuxt'
      await vi.waitFor(() => expect(region().text()).toBe(title))
      expect(document.title).toBe(title)
    }
    finally {
      // what the test found, so that a failure above leaves the head as it was: the page is taken down first, which renders the head again
      wrapper.unmount()
      state.paused = paused
      state.render?.()
      document.title = titleBefore
    }
  })

  // the title of the page that is left is the document's as the error page is set up, and the announcer, which shares its state with the one of that page, is not given it
  it('says its own title, never the one of the page that was left', async () => {
    const titleBefore = document.title
    document.title = 'Glossar - Wetterdienst'
    try {
      const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })
      try {
        const region = () => wrapper.find('.nuxt-route-announcer [aria-live]')
        expect(region().text()).not.toContain('Glossar')
        await vi.waitFor(() => expect(region().text()).toBe('Page not found - Wetterdienst'))
      }
      finally {
        wrapper.unmount()
      }
    }
    finally {
      document.title = titleBefore
    }
  })

  // an error that is cleared leaves the page mounted until the page of the app is set up, and what the head renders then is not this page's to say
  it('says nothing more once the error is cleared', async () => {
    const nuxtApp = useNuxtApp()
    const titleBefore = document.title
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })
    let other: { dispose: () => void } | undefined
    try {
      await vi.waitFor(() => expect(wrapper.find('.nuxt-route-announcer [aria-live]').text()).toBe(document.title))
      const said = wrapper.find('.nuxt-route-announcer [aria-live]').text()
      await nuxtApp.callHook('app:error:cleared', { redirect: undefined })
      // the title that is this page's, rendered by the head after the clear, is not said either
      other = useHead({ title: said })
      await new Promise(resolve => setTimeout(resolve, 50))
      expect(document.title).toBe(said)
      // the clear has emptied the region, and what the head renders for the page that follows is not said
      expect(wrapper.find('.nuxt-route-announcer [aria-live]').text()).toBe('')
    }
    finally {
      other?.dispose()
      wrapper.unmount()
      document.title = titleBefore
    }
  })

  // a 404 is cleared by the router and the page that follows throws one again: the page on the screen is given the new error, and says its title again
  it('says its title again for an error that comes after a clear', async () => {
    const nuxtApp = useNuxtApp()
    const titleBefore = document.title
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })
    try {
      const region = () => wrapper.find('.nuxt-route-announcer [aria-live]')
      await vi.waitFor(() => expect(region().text()).toBe(document.title))
      const heard: string[] = []
      const observer = new MutationObserver(() => heard.push(region().text()))
      observer.observe(region().element, { childList: true, characterData: true, subtree: true })
      await nuxtApp.callHook('app:error:cleared', { redirect: undefined })
      // what the page of the app that follows does to the title meanwhile is not said, nor is the title the head has until the code of Nuxt's page has loaded
      document.title = 'Glossar - Wetterdienst'
      // as `showError` does: the hook is told before the page is given the error, and the head holds the 404's title for a moment
      document.title = 'Page not found - Wetterdienst'
      await nuxtApp.callHook('app:error', serverError as never)
      await nextTick()
      await wrapper.setProps({ error: { ...serverError, statusCode: 503, statusMessage: 'Service problem' } as never })
      await vi.waitFor(() => expect(region().text()).toBe('503 - Service problem | Nuxt'))
      observer.disconnect()
      expect(heard.filter(text => text !== '')).toEqual(['503 - Service problem | Nuxt'])
      expect(wrapper.find('.nuxt-route-announcer').attributes('lang')).toBe('en')
    }
    finally {
      wrapper.unmount()
      document.title = titleBefore
    }
  })

  // Nuxt's page reads its error once, so a 503 given to a page that shows a 500 still has the 500's title: it is what the page says, and the title of the page left is not
  it('says the title of Nuxt\'s page for an error that follows another of its pages after a clear', async () => {
    const nuxtApp = useNuxtApp()
    const titleBefore = document.title
    const wrapper = await mountSuspended(ErrorPage, { props: { error: { ...serverError, statusMessage: 'Service problem' } as never } })
    const region = () => wrapper.find('.nuxt-route-announcer [aria-live]')
    try {
      await vi.waitFor(() => expect(region().text()).toBe('500 - Service problem | Nuxt'))
      await nuxtApp.callHook('app:error:cleared', { redirect: undefined })
      expect(region().text()).toBe('')
      document.title = 'Glossar - Wetterdienst'
      await nuxtApp.callHook('app:error', serverError as never)
      await wrapper.setProps({ error: { ...serverError, statusCode: 503, statusMessage: 'Service problem' } as never })
      const entry = useHead({ title: '500 - Service problem | Nuxt' })
      entry.dispose()
      await vi.waitFor(() => expect(region().text()).toBe('500 - Service problem | Nuxt'))
    }
    finally {
      wrapper.unmount()
      document.title = titleBefore
    }
  })

  // the title of a second 404 is the one of the first: the clear has emptied the region, so saying it again is a change (a screen reader hears it)
  it('says the title of a 404 that follows a 404 again', async () => {
    const nuxtApp = useNuxtApp()
    const titleBefore = document.title
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })
    const region = () => wrapper.find('.nuxt-route-announcer [aria-live]')
    const changes: string[] = []
    const observer = new MutationObserver(() => changes.push(region().text()))
    try {
      await vi.waitFor(() => expect(region().text()).toBe('Page not found - Wetterdienst'))
      observer.observe(region().element, { childList: true, characterData: true, subtree: true })
      await nuxtApp.callHook('app:error:cleared', { redirect: undefined })
      await nuxtApp.callHook('app:error', notFound as never)
      await wrapper.setProps({ error: { ...notFound } as never })
      await vi.waitFor(() => expect(region().text()).toBe('Page not found - Wetterdienst'))
      expect(changes).toEqual(['', 'Page not found - Wetterdienst'])
    }
    finally {
      observer.disconnect()
      wrapper.unmount()
      document.title = titleBefore
    }
  })

  it('injects no script into the page: the Content Security Policy would refuse it', async () => {
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })

    // Nuxt's page puts its script at the end of the body (`tagPosition: 'bodyClose'`), so every script is looked at;
    // the wrapper is not attached to the document, so the button is looked for in the wrapper
    const inline = [...document.querySelectorAll('script')].filter(script => /history|data-back/.test(script.textContent ?? ''))
    expect(inline).toEqual([])
    expect(wrapper.find('[data-back-previous]').exists()).toBe(false)
  })

  it('has no back button where there is no page of the app to go back to', async () => {
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })

    expect(wrapper.findAll('button')).toHaveLength(0)
  })

  it('has a back button where the router knows the page before, which goes back', async () => {
    window.history.replaceState({ back: '/about' }, '')
    vi.spyOn(window.history, 'length', 'get').mockReturnValue(2)
    const back = vi.spyOn(useRouter(), 'back').mockImplementation(() => {})
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })

    const buttons = wrapper.findAll('button')
    expect(buttons).toHaveLength(1)
    expect(buttons[0]!.text()).toBe('Go back')
    await buttons[0]!.trigger('click')
    expect(back).toHaveBeenCalledOnce()
  })

  it('has a back button where the page was reached from a page of the app by a full load', async () => {
    vi.spyOn(window.history, 'length', 'get').mockReturnValue(2)
    vi.spyOn(document, 'referrer', 'get').mockReturnValue(`${window.location.origin}/about`)
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })

    expect(wrapper.findAll('button')).toHaveLength(1)
  })

  it('has none where a tab was opened at the address: the referrer is the app\'s, and there is nothing to go back to', async () => {
    vi.spyOn(window.history, 'length', 'get').mockReturnValue(1)
    vi.spyOn(document, 'referrer', 'get').mockReturnValue(`${window.location.origin}/about`)
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })

    expect(wrapper.findAll('button')).toHaveLength(0)
  })

  it('has none where the referrer is another site', async () => {
    vi.spyOn(window.history, 'length', 'get').mockReturnValue(3)
    vi.spyOn(document, 'referrer', 'get').mockReturnValue('https://example.org/link')
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })

    expect(wrapper.findAll('button')).toHaveLength(0)
  })

  it('leaves every other error to Nuxt\'s own page', async () => {
    const wrapper = await mountSuspended(ErrorPage, { props: { error: serverError as never } })

    expect(wrapper.text()).toContain('500')
    expect(wrapper.text()).toContain('Internal server error')
    expect(wrapper.text()).not.toContain('There is no page at this address')
  })

  it('shows nothing, not even the path, where the page is framed by another origin outside the widget', async () => {
    framed.blank = true
    const wrapper = await mountSuspended(ErrorPage, { props: { error: notFound as never } })

    expect(wrapper.text()).toBe('')
    expect(wrapper.html()).not.toContain('nonexistent')
  })
})
