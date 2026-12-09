import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { gotoWaitsForHydration } from './hydration'

// Which language a visitor is shown, as nuxt.config.ts configures it (GH-2610): the `wd_lang` cookie
// first, then the browser's languages, then German. `tests/nuxt/utils/i18n-detection.test.ts` pins
// how a browser tag is matched to a locale; this drives a real page load, where the cookie, the
// browser's languages and the fallback are put together, with the region tags no locale spells out.
// The server renders the page (GH-4668) from the cookie and `Accept-Language`, and the browser takes it over from the cookie and navigator.languages: a browser
// sends the same list in both, so this sends the header as the browser's list too (`locale` sets the first language only), and the two agree.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const localesDir = fileURLToPath(new URL('../../i18n/locales', import.meta.url))

/** The home page tagline of a locale: a sentence that tells the locales apart. */
function tagline(locale: string): string {
  return JSON.parse(readFileSync(`${localesDir}/${locale}.json`, 'utf-8')).home.tagline
}

const COOKIE = 'wd_lang'

/** The header a browser sends for its languages: the first as it is, the others with the weights a browser gives them */
function acceptLanguage(languages: string[]): string {
  return languages.map((language, index) => index === 0 ? language : `${language};q=${(1 - index / 10).toFixed(1)}`).join(',')
}

/** The browser languages, as navigator.languages carries them. */
const visits: { name: string, languages: string[], cookie?: string, shown: string }[] = [
  { name: 'de-AT opens in German', languages: ['de-AT'], shown: 'de' },
  { name: 'en-US opens in English', languages: ['en-US'], shown: 'en' },
  { name: 'fr-CH opens in French', languages: ['fr-CH'], shown: 'fr' },
  { name: 'pt-BR, which the app has no translation for, opens in German', languages: ['pt-BR'], shown: 'de' },
  { name: 'pt-BR then en-US opens in English', languages: ['pt-BR', 'en-US'], shown: 'en' },
  { name: 'the cookie wins over the browser', languages: ['en-US'], cookie: 'pl', shown: 'pl' },
  { name: 'a cookie naming no locale is ignored', languages: ['en-US'], cookie: 'xx', shown: 'en' },
]

for (const { name, languages, cookie, shown } of visits) {
  test.describe(name, () => {
    test.use({ locale: languages[0] })

    test('is shown the right language on first load', async ({ page, context, baseURL }) => {
      await context.addInitScript((list) => {
        // the client side reads navigator.languages, which `locale` sets to the first one only
        Object.defineProperty(navigator, 'languages', { get: () => list })
      }, languages)
      // the page is asked for with the whole list, as a browser sends it (`locale` makes the header the first language only, and wins over the headers of a context)
      await context.route('**/*', route => route.request().resourceType() === 'document'
        ? route.continue({ headers: { ...route.request().headers(), 'accept-language': acceptLanguage(languages) } })
        : route.fallback())
      if (cookie)
        await context.addCookies([{ name: COOKIE, value: cookie, url: baseURL! }])
      await page.goto('/')
      await expect(page.getByRole('main').getByText(tagline(shown), { exact: true })).toBeVisible()
    })
  })
}

test.describe('picking a language', () => {
  test.use({ locale: 'en-US' })

  test('is remembered in the wd_lang cookie for the next visit', async ({ page, context }) => {
    await page.goto('/settings')
    await expect(page.getByRole('heading', { name: 'Settings' }).first()).toBeVisible()
    // the language select on the settings page: choose Deutsch
    await page.getByRole('combobox').first().click()
    await page.getByRole('option', { name: /Deutsch/ }).click()
    await expect(page.getByText('Einstellungen').first()).toBeVisible()

    const cookies = await context.cookies()
    expect(cookies.find(c => c.name === COOKIE)?.value).toBe('de')

    await page.goto('/')
    await expect(page.getByRole('main').getByText(tagline('de'), { exact: true })).toBeVisible()
  })
})
