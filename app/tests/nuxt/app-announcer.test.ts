import { mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '~/app.vue'

// The route announcer says the page's title after a navigation (WCAG 4.1.3), in the language of that title (GH-4724, WCAG 3.1.2): the language of the page, except
// on the pages that are in a language of their own. `NuxtRouteAnnouncer` takes the attribute on its root, which holds the live region, so the region is read in it.
// (The pages that have a language of their own are held in a browser: `docs-language.spec.ts` for the documentation and the privacy policy, and
// `tests/unit/title-language.test.ts` for the rule.)

const eventually = (check: () => void) => vi.waitFor(check, { timeout: 12_000 })

/** The language the live region is read in: the nearest `lang` above it */
const languageOfRegion = (wrapper: Awaited<ReturnType<typeof mountSuspended>>) => wrapper.find('.nuxt-route-announcer [aria-live]').element.closest('[lang]')?.getAttribute('lang')

/** Mounts the app at a page in a language, reads the language of the region, and takes the app down again with the language back to English */
async function languageAt(code: 'de-hh' | 'fr', route: string) {
  await useNuxtApp().$i18n.setLocale(code)
  let wrapper: Awaited<ReturnType<typeof mountSuspended>> | undefined
  try {
    wrapper = await mountSuspended(App, { route })
    // the page is the one asked for (this environment has no prefix of a language, so the page is the path)
    await eventually(() => expect(wrapper!.find('.nuxt-route-announcer [aria-live]').text()).toContain('Wetterdienst'))
    return languageOfRegion(wrapper)
  }
  finally {
    wrapper?.unmount()
    await useNuxtApp().$i18n.setLocale('en')
  }
}

describe('the route announcer', { timeout: 20_000 }, () => {
  const realFetch = globalThis.fetch
  beforeEach(() => {
    globalThis.fetch = vi.fn().mockImplementation(async () => new Response(JSON.stringify({ version: '0.0.0' }), { status: 200 }))
  })
  afterEach(() => {
    globalThis.fetch = realFetch
  })

  it('is in the language of the page on a page that follows it, which is the tag of the text and not the code of the locale', async () => {
    // `de-hh` is Low German
    expect(await languageAt('de-hh', '/glossary')).toBe('nds')
  })

  it('is in the language of the title where the page has a language of its own: the English text of the privacy policy in a language that has no German one', async () => {
    // not `fr`: the page's path says it, and the router's, not the app's, is read
    expect(await languageAt('fr', '/privacy')).toBe('en')
  })
})
