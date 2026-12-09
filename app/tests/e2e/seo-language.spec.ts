import { expect, test } from '@playwright/test'
import { DEFAULT_LOCALE, LOCALES, localizedPath } from '../../shared/utils/locales'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The language of the shell is the language of the page (GH-4106, GH-4669). The server writes the head of the HTML in the language of the URL (`/de/about` is
// German, `/about` English), and the app renders the same language for the URL, so a crawler that runs no script and one that does read one language for one
// URL. This drives both for a URL in each language: the HTML a request without a script gets, and the page a browser shows. They must agree on the `lang` of
// `<html>` and on the title. Neither the browser's `Accept-Language` nor the cookie is read for it (`tests/e2e/locale-urls.spec.ts`).

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

for (const { code } of LOCALES) {
  test.describe(`the URL of ${code}`, () => {
    // a browser that asks for another language: the URL decides
    test.use({ locale: code === 'fr' ? 'pl-PL' : 'fr-FR' })

    test('is told the same language by the shell and by the page', async ({ page, baseURL, request }) => {
      await mockBackend(page, baseURL!)
      const path = localizedPath(code, '/support')

      const raw = await (await request.get(path, { headers: { 'Accept-Language': 'cs' } })).text()
      const rawLang = /<html[^>]* lang="([^"]*)"/.exec(raw)?.[1]
      const rawTitle = /<title>([^<]*)<\/title>/.exec(raw)?.[1]
      expect(rawLang, 'the shell says its language').toBeTruthy()
      expect(rawTitle, 'the shell has a title').toBeTruthy()

      // The page is loaded from the same URL, so the shell it gets already says the server's language and title, and an assertion on them would pass
      // before the app has run. The shell is rewritten to values no language has, so that only the mounted app (its i18n, `useHead`) can set the expected ones.
      await page.route(url => url.pathname === path, async (route) => {
        if (route.request().resourceType() !== 'document')
          return route.continue()
        const response = await route.fetch()
        const body = (await response.text())
          .replace(/(<html[^>]* lang=")[^"]*"/, '$1zz"')
          .replace(/<title>[^<]*<\/title>/, '<title>__shell__</title>')
        return route.fulfill({ response, body })
      })
      await page.goto(path)
      await expect(page.locator('html')).toHaveAttribute('lang', rawLang!)
      // the title is plain text in the shell, and escaped as HTML there
      await expect(page).toHaveTitle(rawTitle!.replaceAll('&amp;', '&'))
      await expect(page).toHaveURL(new RegExp(`${path}$`))
    })
  })
}

// A request with no language at all, a crawler's, is told the page of its URL: with no prefix, English. Nothing about the request changes it.
test.describe('a request that asks for no language, or for one the app has none of', () => {
  test('gets the English head at a URL with no prefix', async ({ request }) => {
    for (const language of ['', 'pt-BR', 'de-DE,de;q=0.9', '*']) {
      const html = await (await request.get('/about', { headers: { 'Accept-Language': language } })).text()

      expect(html, language).toMatch(/<html\s+lang="en"/)
      expect(html, language).toContain('<title>About - Wetterdienst</title>')
    }
  })

  test('gets the head of the language at its URL', async ({ request }) => {
    const html = await (await request.get('/de/about', { headers: { 'Accept-Language': 'pt-BR' } })).text()

    expect(html).toMatch(/<html\s+lang="de"/)
    expect(html).toContain('<title>Über uns - Wetterdienst</title>')
    expect(DEFAULT_LOCALE).toBe('en')
  })
})

test.describe('the widget', () => {
  test('is left out of the index in every language', async ({ request }) => {
    for (const language of ['de', 'en-US', 'fr']) {
      const response = await request.get('/widget', { headers: { 'Accept-Language': language } })
      expect(response.headers()['x-robots-tag'], language).toBe('noindex')
      expect(await response.text(), language).toContain('<meta name="robots" content="noindex">')
    }
  })
})
