import { mountSuspended } from '@nuxt/test-utils/runtime'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '~/app.vue'

// The route announcer says the page's title after a navigation (WCAG 4.1.3), in the language of that title (GH-4724, WCAG 3.1.2): the language of the page, except
// on the pages that are in a language of their own. `NuxtRouteAnnouncer` takes the attribute on its root, which holds the live region, so the region is read in it.
// (The pages that have a language of their own are held in a browser: `docs-language.spec.ts` for the documentation and the privacy policy, and
// `tests/unit/title-language.test.ts` for the rule.)

const eventually = (check: () => void) => vi.waitFor(check, { timeout: 12_000 })

/** The language the live region is read in: the nearest `lang` above it */
const languageOfRegion = (wrapper: Awaited<ReturnType<typeof mountSuspended>>) => wrapper.find('.nuxt-route-announcer [aria-live]').element.closest('[lang]')?.getAttribute('lang')

describe('the route announcer', { timeout: 20_000 }, () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn().mockImplementation(async () => new Response(JSON.stringify({ version: '0.0.0' }), { status: 200 }))
  })

  it('is in the language of the page on a page that follows it, which is the tag of the text and not the code of the locale', async () => {
    await useNuxtApp().$i18n.setLocale('de-hh')
    let wrapper: Awaited<ReturnType<typeof mountSuspended>> | undefined
    try {
      wrapper = await mountSuspended(App, { route: '/de-hh/glossary' })

      // `de-hh` is Low German
      await eventually(() => expect(languageOfRegion(wrapper!)).toBe('nds'))
    }
    finally {
      wrapper?.unmount()
      await useNuxtApp().$i18n.setLocale('en')
    }
  })
})
