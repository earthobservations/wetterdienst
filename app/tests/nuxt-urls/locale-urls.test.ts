import { mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { UApp } from '#components'
import App from '~/app.vue'
import AppFooter from '~/components/AppFooter.vue'
import AppHeader from '~/components/AppHeader.vue'

// The app with a URL for each language (GH-4669), with the strategy of its own configuration (`prefix_except_default`): the routes, the links of the shell, the
// picker, the cookie and the move of a remembered language. The other `nuxt` tests run with no prefixes, which they need to choose a language with `setLocale`
// and mount (`vitest.config.ts`); the pages themselves are in `tests/e2e/locale-urls.spec.ts`.

const SITE = 'https://wetterdienst.eobs.org'

/** The path the router is on */
const here = () => useRouter().currentRoute.value.fullPath

function hrefs(wrapper: { findAll: (selector: string) => Array<{ attributes: (name: string) => string | undefined }> }): string[] {
  return wrapper.findAll('a[href^="/"]').map(link => link.attributes('href')!)
}

/** `useLanguage`, which needs a component to be called in */
async function language() {
  // (`mountSuspended` goes to the route it is given, `/` where it is given none: to the page that is open)
  const harness = await mountSuspended(defineComponent({ setup: () => useLanguage(), render: () => h('div') }), { route: here() })
  return harness.vm as unknown as ReturnType<typeof useLanguage>
}

/** A component of the shell, in the app's own `UApp`, which its tooltips need */
function inApp(component: object, route: string) {
  return mountSuspended(defineComponent({ setup: () => () => h(UApp, null, { default: () => h(component) }) }), { route })
}

function cookie(): string | undefined {
  return document.cookie.split('; ').find(entry => entry.startsWith('wd_lang_pick='))?.slice('wd_lang_pick='.length)
}

beforeEach(async () => {
  globalThis.fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ version: '0.0.0' }), { status: 200 }))
  document.cookie = 'wd_lang_pick=; path=/; max-age=0'
  await useRouter().push('/')
  await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('en'))
})

afterEach(async () => {
  document.cookie = 'wd_lang_pick=; path=/; max-age=0'
  await useRouter().push('/')
})

describe('the configuration', () => {
  it('gives English no prefix and the others one, and detects no language', () => {
    const { $i18n } = useNuxtApp()
    expect($i18n.defaultLocale).toBe('en')
    expect($i18n.strategy).toBe('prefix_except_default')
    expect(useRuntimeConfig().public.i18n.detectBrowserLanguage).toBeFalsy()
    expect($i18n.localeCodes.value).toHaveLength(11)
  })
})

describe('the path of a page in a language', () => {
  it('is English with no prefix and the others with theirs', async () => {
    const localePath = useLocalePath()
    expect(localePath('/about')).toBe('/about')
    expect(localePath('/')).toBe('/')
    expect(localePath('/about', 'de')).toBe('/de/about')
    expect(localePath('/', 'de')).toBe('/de')
    expect(localePath('/about', 'de-hh')).toBe('/de-hh/about')
    expect(localePath('/providers/dwd', 'fr')).toBe('/fr/providers/dwd')
    expect(localePath({ path: '/glossary', query: { topic: 'temperature' } }, 'es')).toBe('/es/glossary?topic=temperature')
    expect(localePath('/explorer?mode=station&stations=1', 'pl')).toBe('/pl/explorer?mode=station&stations=1')
    expect(localePath('/methods#works', 'nl')).toBe('/nl/methods#works')
  })

  it('has no prefix for the documentation and the widget, in any language', () => {
    const localePath = useAppLocalePath()
    for (const locale of ['en', 'de', 'de-hh'] as const) {
      expect(localePath('/docs', locale)).toBe('/docs')
      expect(localePath('/docs/usage/python-api', locale)).toBe('/docs/usage/python-api')
      expect(localePath('/docs/usage/restapi#mcp-endpoint', locale)).toBe('/docs/usage/restapi#mcp-endpoint')
      expect(localePath('/widget', locale)).toBe('/widget')
      expect(localePath('/widget?station=10381&theme=dark', locale)).toBe('/widget?station=10381&theme=dark')
    }
  })

  it('is the language of the page that is open, for a link with none given', async () => {
    await useRouter().push('/de/about')
    await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('de'))
    expect(useLocalePath()('/explorer')).toBe('/de/explorer')
  })

  it('takes the language of a URL for the page: `/fr/about` is French, `/about` English', async () => {
    await useRouter().push('/fr/about')
    await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('fr'))
    await useRouter().push('/about')
    await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('en'))
  })
})

describe('the picker', () => {
  it('writes the cookie and moves to the page in the language, and back', async () => {
    await useRouter().push('/glossary?topic=temperature')
    const { pick } = await language()

    await pick('de')
    await vi.waitFor(() => expect(here()).toBe('/de/glossary?topic=temperature'))
    expect(useNuxtApp().$i18n.locale.value).toBe('de')
    expect(cookie()).toBe('de')

    await pick('en')
    await vi.waitFor(() => expect(here()).toBe('/glossary?topic=temperature'))
    expect(useNuxtApp().$i18n.locale.value).toBe('en')
    expect(cookie()).toBe('en')
  })

  it('changes the language of the documentation and not its URL', async () => {
    await useRouter().push('/docs/usage/python-api')
    await (await language()).pick('fr')
    await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('fr'))
    expect(here()).toBe('/docs/usage/python-api')
    expect(cookie()).toBe('fr')
  })

  it('remembers a code of the app only', async () => {
    await (await language()).pick('xx')
    expect(cookie()).toBeUndefined()
    expect(here()).toBe('/')
  })

  it('is the only thing that writes the cookie: a URL in a language, opened, leaves none', async () => {
    await useRouter().push('/pl/about')
    await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('pl'))
    await useRouter().push('/cs/support')
    await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('cs'))
    expect(cookie()).toBeUndefined()
  })
})

describe('a remembered language', () => {
  /** What the plugin does once the page is up */
  const mounted = () => useNuxtApp().callHook('app:mounted', useNuxtApp().vueApp)

  it('moves a page with no prefix to its URL in the language, keeping the query and the anchor', async () => {
    document.cookie = 'wd_lang_pick=de; path=/'
    await useRouter().push('/glossary?topic=temperature#top')
    await mounted()
    await vi.waitFor(() => expect(here()).toBe('/de/glossary?topic=temperature#top'))
    expect(useNuxtApp().$i18n.locale.value).toBe('de')
  })

  it('is not undone by a tool that writes its state to the query while the move is under way: that navigation goes to the language\'s page too', async () => {
    document.cookie = 'wd_lang_pick=de; path=/'
    await useRouter().push('/glossary')
    const move = mounted()
    // a moment on, as a tool is (the move is on its way, the messages of the language are being loaded)
    await new Promise(resolve => setTimeout(resolve, 0))
    // what a tool does (`router.replace({ query })`): relative to the page it is on, which has no prefix yet
    void useRouter().replace({ query: { topic: 'wind' } }).catch(() => {})
    await move
    await vi.waitFor(() => expect(here()).toBe('/de/glossary?topic=wind'))
    await new Promise(resolve => setTimeout(resolve, 100))
    expect(here()).toBe('/de/glossary?topic=wind')
    expect(useNuxtApp().$i18n.locale.value).toBe('de')
  })

  it('leaves the reader where they went: a link clicked while the language loads is not undone by the move, and the page keeps its own language', async () => {
    document.cookie = 'wd_lang_pick=de; path=/'
    await useRouter().push('/about')
    // the messages of the language are slow to come
    const i18n = useNuxtApp().$i18n
    const load = i18n.loadLocaleMessages.bind(i18n)
    const slow = vi.spyOn(i18n, 'loadLocaleMessages').mockImplementation(async (locale) => {
      await new Promise(resolve => setTimeout(resolve, 100))
      return load(locale)
    })
    const move = mounted()
    await useRouter().push('/support')
    await move
    slow.mockRestore()
    await new Promise(resolve => setTimeout(resolve, 200))
    expect(here()).toBe('/support')
    expect(useNuxtApp().$i18n.locale.value).toBe('en')
  })

  it('moves the home page to `/de`', async () => {
    document.cookie = 'wd_lang_pick=de; path=/'
    await mounted()
    await vi.waitFor(() => expect(here()).toBe('/de'))
  })

  it('does not move a URL that names a language', async () => {
    document.cookie = 'wd_lang_pick=de; path=/'
    await useRouter().push('/fr/about')
    await mounted()
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(here()).toBe('/fr/about')
    expect(useNuxtApp().$i18n.locale.value).toBe('fr')
  })

  it('does not read the cookie the module wrote before the URLs had a language', async () => {
    document.cookie = 'wd_lang=de; path=/'
    await useRouter().push('/about')
    await mounted()
    await new Promise(resolve => setTimeout(resolve, 50))
    expect(here()).toBe('/about')
    expect(useNuxtApp().$i18n.locale.value).toBe('en')
    document.cookie = 'wd_lang=; path=/; max-age=0'
  })

  it('does not move anyone with no cookie, or one that names no language, or English', async () => {
    for (const value of ['', 'xx', 'en']) {
      document.cookie = `wd_lang_pick=${value}; path=/`
      await useRouter().push('/about')
      await mounted()
      await new Promise(resolve => setTimeout(resolve, 50))
      expect(here(), value).toBe('/about')
      expect(useNuxtApp().$i18n.locale.value, value).toBe('en')
    }
  })

  it('shows the documentation in the language without moving it', async () => {
    document.cookie = 'wd_lang_pick=de; path=/'
    await useRouter().push('/docs/usage/python-api')
    await mounted()
    await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('de'))
    expect(here()).toBe('/docs/usage/python-api')
  })

  it('replaces the page in the history', async () => {
    await useRouter().push('/support')
    document.cookie = 'wd_lang_pick=de; path=/'
    await useRouter().push('/about')
    const length = window.history.length
    await mounted()
    await vi.waitFor(() => expect(here()).toBe('/de/about'))
    expect(window.history.length).toBe(length)
  })
})

describe('the links of the shell', () => {
  it('lead to English pages with no prefix, in English', async () => {
    const footer = await inApp(AppFooter, '/about')
    const links = hrefs(footer)
    expect(links).toContain('/about')
    expect(links).toContain('/explorer')
    expect(links).toContain('/docs')
    expect(links.filter(href => /^\/(?:de|fr|es|it|pl|nl|cs|da|lb|de-hh)(?:\/|$)/.test(href))).toEqual([])
  })

  it('lead to the pages in the language of the page, and to the documentation as it is', async () => {
    await useRouter().push('/de/about')
    await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('de'))
    const header = await inApp(AppHeader, '/de/about')
    const footer = await inApp(AppFooter, '/de/about')
    for (const wrapper of [header, footer]) {
      const links = hrefs(wrapper).filter(href => !href.startsWith('/_'))
      expect(links.length).toBeGreaterThan(5)
      for (const href of links) {
        if (/^\/(?:docs|third-party)/.test(href))
          continue
        expect(href, href).toMatch(/^\/de(?:\/|$)/)
      }
    }
    expect(hrefs(footer)).toContain('/de/about')
    expect(hrefs(footer)).toContain('/docs')
    expect(hrefs(header)).toContain('/de')
  })

  it('stay in the language of the page after the visitor has moved on', async () => {
    await useRouter().push('/fr/about')
    await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('fr'))
    const footer = await inApp(AppFooter, '/fr/about')
    expect(hrefs(footer)).toContain('/fr/impressum')
    expect(hrefs(footer)).not.toContain('/impressum')
  })
})

describe('the head of the page in each language', () => {
  const head = (selector: string) => [...document.head.querySelectorAll<HTMLElement>(selector)]
  const canonical = () => head('link[rel="canonical"]').map(link => link.getAttribute('href'))
  const alternates = () => head('link[rel="alternate"][hreflang]').map(link => [link.getAttribute('hreflang'), link.getAttribute('href')])

  async function open(path: string) {
    await mountSuspended(App, { route: path })
  }

  it('is English at a URL with no prefix: its own canonical, the alternates and x-default', async () => {
    await open('/about')
    await vi.waitFor(() => expect(canonical()).toEqual([`${SITE}/about`]))
    expect(document.documentElement.lang).toBe('en')
    expect(document.head.querySelector('meta[property="og:locale"]')?.getAttribute('content')).toBe('en_GB')
    await vi.waitFor(() => expect(alternates()).toHaveLength(12))
    expect(alternates()).toContainEqual(['x-default', `${SITE}/about`])
    expect(alternates()).toContainEqual(['de', `${SITE}/de/about`])
    expect(alternates()).toContainEqual(['nds', `${SITE}/de-hh/about`])
    expect(alternates()).toContainEqual(['en', `${SITE}/about`])
  })

  it.each([
    ['de', 'de', 'de_DE'],
    ['fr', 'fr', 'fr_FR'],
    ['de-hh', 'nds', 'nds_DE'],
  ])('is its own at /%s/about: the canonical link of the language, `lang` %s, og:locale %s', async (code, lang, og) => {
    await open(`/${code}/about`)
    await vi.waitFor(() => expect(canonical()).toEqual([`${SITE}/${code}/about`]))
    expect(document.documentElement.lang).toBe(lang)
    expect(document.head.querySelector('meta[property="og:locale"]')?.getAttribute('content')).toBe(og)
    expect(document.head.querySelector('meta[property="og:url"]')?.getAttribute('content')).toBe(`${SITE}/${code}/about`)
    await vi.waitFor(() => expect(alternates()).toHaveLength(12))
    expect(alternates()).toContainEqual(['x-default', `${SITE}/about`])
  })

  it('has the home page of a language at `/de`, and the page in no index at none', async () => {
    await open('/de')
    await vi.waitFor(() => expect(canonical()).toEqual([`${SITE}/de`]))
    await open('/de/settings')
    await vi.waitFor(() => expect(canonical()).toEqual([]))
    expect(alternates()).toEqual([])
    expect(document.head.querySelector('meta[name="robots"]')?.getAttribute('content')).toBe('noindex')
  })

  it('has no alternates for the documentation', async () => {
    await open('/docs')
    await vi.waitFor(() => expect(alternates()).toEqual([]))
  })
})
