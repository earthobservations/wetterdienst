import type { test as base, Page } from '@playwright/test'
import { DEFAULT_LOCALE, isLocaleCode, LANGUAGE_COOKIE, localeOf, LOCALES } from '../../shared/utils/locales'

/**
 * Waits until the page is in the language the browser's cookie remembers (GH-4669). A visitor who picked a language is taken from the URL with no prefix to
 * the language's URL once the page is up (`app/plugins/remembered-language.client.ts`), and a test that has set the cookie acts on the page after that,
 * not on the English one it was sent: the URL names a language, or, where the page has no URL of each language (the documentation, the widget), `<html lang>` is
 * the language's. A page that is no page of the app is not moved, and is waited for ten seconds in vain: a test that opens one with a language cookie set pays for it.
 *
 * @param page The page that has been asked for
 */
async function languageSettled(page: Page): Promise<void> {
  const cookie = (await page.context().cookies()).find(entry => entry.name === LANGUAGE_COOKIE)?.value
  if (!isLocaleCode(cookie) || cookie === DEFAULT_LOCALE)
    return
  const codes = LOCALES.map(locale => locale.code).filter(code => code !== DEFAULT_LOCALE)
  await page.waitForFunction(({ tag, codes }) => {
    const path = location.pathname.toLowerCase()
    // the move is over (the app says so in its state), and the page is made anew in the language
    const state = (window as unknown as { useNuxtApp?: () => { payload: { state: Record<string, unknown> } } }).useNuxtApp?.().payload.state
    const arrived = !state?.['$slanguage-moving']
    return arrived && (codes.some(code => path === `/${code}` || path.startsWith(`/${code}/`)) || document.documentElement.lang === tag)
  }, { tag: localeOf(cookie).tag, codes }, { timeout: 10_000 }).catch(() => {})
}

/**
 * Waits until the browser has taken the page over from the server's (GH-4668). The server's page is on the screen at once, with nothing in it yet
 * answering a key or a click; a test that acts on it straight after `goto` would race the script. `isHydrating` of the Nuxt app is false once the
 * first render is done and the handlers are on. A page of the app that does not get there is a failure; an address that is no page of the app (a file, an error answer) has no app to wait for.
 *
 * @param page The page that has been asked for
 */
export async function hydrated(page: Page): Promise<void> {
  await page.waitForFunction(() => {
    const nuxt = (window as unknown as { useNuxtApp?: () => { isHydrating: boolean } }).useNuxtApp
    return Boolean(nuxt) && !nuxt!().isHydrating
  }, null, { timeout: 15_000 }).catch(async (error: unknown) => {
    // a page of the app that never gets its script is a failure of the page; an address with no app in it (a file, an error answer) is not waited for
    const isApp = await page.evaluate(() => Boolean(document.getElementById('__nuxt'))).catch(() => false)
    // a navigation that ends the page while it is waited for is the test's own, not a page that never hydrates
    if (isApp && error instanceof Error && error.name === 'TimeoutError')
      throw error
  })
  if (await page.evaluate(() => Boolean(document.getElementById('__nuxt'))).catch(() => false))
    await languageSettled(page)
}

/**
 * Makes every `page.goto` and `page.reload` of the tests of a file return once the page is the browser's (see `hydrated`): `test.beforeEach` of the file, which calls this
 * with its `test`. A test that wants the page before its script has run (what a crawler sees) uses `request`, not a page.
 *
 * @param test The `test` of `@playwright/test` the file uses
 */
export function gotoWaitsForHydration(test: typeof base): void {
  test.beforeEach(({ page }) => {
    const goto = page.goto.bind(page)
    page.goto = async (url, options) => {
      const response = await goto(url, options)
      await hydrated(page)
      return response
    }
    const reload = page.reload.bind(page)
    page.reload = async (options) => {
      const response = await reload(options)
      await hydrated(page)
      return response
    }
  })
}
