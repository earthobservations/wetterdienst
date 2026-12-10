import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { LOCALES, localizedPath } from '../../shared/utils/locales'
import { gotoWaitsForHydration } from './hydration'

// Which language a visitor is shown (GH-2610, GH-4669): the language of the URL, and nothing the browser sends. `/de` is German and `/` English, whatever the
// browser's languages are (there is no guessing from them: a crawler and a visitor who follow one link read one page); the `wd_lang_pick` cookie of a visitor who
// picked a language moves them from a URL with no prefix to the language's own, in the browser, and only a cookie that names a language of the app does.
// `tests/e2e/locale-urls.spec.ts` drives the URLs, the picker and the server's side of it; this drives what a first load shows with the browser's own languages.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const localesDir = fileURLToPath(new URL('../../i18n/locales', import.meta.url))

/** The home page tagline of a locale: a sentence that tells the locales apart. */
function tagline(locale: string): string {
  return JSON.parse(readFileSync(`${localesDir}/${locale}.json`, 'utf-8')).home.tagline
}

const COOKIE = 'wd_lang_pick'

/** The header a browser sends for its languages: the first as it is, the others with the weights a browser gives them */
function acceptLanguage(languages: string[]): string {
  return languages.map((language, index) => index === 0 ? language : `${language};q=${(1 - index / 10).toFixed(1)}`).join(',')
}

/** The browser languages, as navigator.languages carries them, and the cookie it holds, for the page at `/`. */
const visits: { name: string, languages: string[], cookie?: string, shown: string }[] = [
  { name: 'de-AT opens in English, as a URL with no prefix is', languages: ['de-AT'], shown: 'en' },
  { name: 'en-US opens in English', languages: ['en-US'], shown: 'en' },
  { name: 'fr-CH opens in English too', languages: ['fr-CH', 'de'], shown: 'en' },
  { name: 'pt-BR, which the app has no translation for, opens in English', languages: ['pt-BR'], shown: 'en' },
  { name: 'the cookie moves the visitor to the language it names', languages: ['en-US'], cookie: 'pl', shown: 'pl' },
  { name: 'the cookie wins over the browser', languages: ['de-DE'], cookie: 'fr', shown: 'fr' },
  { name: 'a cookie naming no locale is ignored', languages: ['de-DE'], cookie: 'xx', shown: 'en' },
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

test.describe('the URL of a language', () => {
  test.use({ locale: 'en-US' })

  for (const { code } of LOCALES) {
    test(`${localizedPath(code, '/')} shows ${code} to a browser that asks for English`, async ({ page }) => {
      await page.goto(localizedPath(code, '/'))
      await expect(page.getByRole('main').getByText(tagline(code), { exact: true })).toBeVisible()
    })
  }
})

test.describe('picking a language', () => {
  test.use({ locale: 'en-US' })

  test('is remembered in the wd_lang_pick cookie for the next visit', async ({ page, context }) => {
    await page.goto('/settings')
    await expect(page.getByRole('heading', { name: 'Settings' }).first()).toBeVisible()
    // the language select on the settings page: choose Deutsch
    await page.getByRole('combobox').first().click()
    await page.getByRole('option', { name: /Deutsch/ }).click()
    await expect(page.getByText('Einstellungen').first()).toBeVisible()
    await expect(page).toHaveURL(/\/de\/settings$/)

    const cookies = await context.cookies()
    expect(cookies.find(c => c.name === COOKIE)?.value).toBe('de')

    await page.goto('/')
    await expect(page.getByRole('main').getByText(tagline('de'), { exact: true })).toBeVisible()
    await expect(page).toHaveURL(/\/de$/)
  })
})
