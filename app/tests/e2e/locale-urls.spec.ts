import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { languageMoveScript } from '../../shared/utils/language-move'
import { DEFAULT_LOCALE, LANGUAGE_COOKIE, localeOf, LOCALES, localizedPath } from '../../shared/utils/locales'
import { SEO_ROUTES } from '../../shared/utils/seo'
import { mockBackend } from './accessibility/mock-backend'
import { stubDocsPicture } from './docs-picture'
import { gotoWaitsForHydration } from './hydration'

// A URL for each language (GH-4669): English has none, so `/about` is English and every link ever given out shows it; the other ten languages are prefixed
// (`/de/about`). The server renders the language of the URL, whoever asks, with no redirect and no `Vary`; only a language the visitor picked (the `wd_lang_pick`
// cookie, written by the picker alone) moves them, in the browser, once the page is up, and only from a URL with no prefix. The pages are read without a browser
// (what a crawler gets) and with one (what a visitor does).

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const HOST = 'https://wetterdienst.eobs.org'
const OTHERS = LOCALES.filter(locale => locale.code !== DEFAULT_LOCALE)

const messages = (code: string) => JSON.parse(readFileSync(fileURLToPath(new URL(`../../i18n/locales/${code}.json`, import.meta.url)), 'utf-8'))

/** Whether the head has the canonical link: the tag carries the nonce of the response, which comes first */
function hasCanonical(html: string, url: string): boolean {
  return [...html.matchAll(/<link\s[^>]*>/g)].some(tag => /\srel="canonical"/.test(tag[0]) && tag[0].includes(` href="${url}"`))
}

/** The `<a href>` of the page that lead into the app (a path, not `//host`), without the file URLs of the build */
function internalLinks(html: string): string[] {
  return [...html.matchAll(/<a\s[^>]*?href="(\/[^"/][^"]*|\/)"/g)].map(match => match[1]!.replaceAll('&amp;', '&')).filter(href => !href.startsWith('/_'))
}

/** Where a link may lead with no prefix of a language, in the pages that have one: the documentation (English), the widget, the server's own routes and files */
const NEVER_PREFIXED = /^\/(?:docs(?:[/?#]|$)|widget(?:[/?#]|$)|api\/|mcp(?:[/?#]|$)|openapi\.json|third-party-licenses\.txt|stripes\.svg|meteogram\.svg|warnings\.svg|llms)/

const PAGES = ['/about', '/methods', '/glossary', '/measurement', '/support', '/impressum', '/datenschutz', '/api', '/explorer', '/meteogram', '/stripes', '/compare', '/map', '/radar', '/kostra', '/history', '/query']

test.describe('what the server sends', () => {
  test('is the language of the URL, in every language, whatever the request asks for', async ({ request }) => {
    for (const { code, tag } of LOCALES) {
      const path = code === DEFAULT_LOCALE ? '/glossary' : `/${code}/glossary`
      // a browser that asks for a language and a cookie of another: neither is read
      const response = await request.get(path, { headers: { 'Accept-Language': code === 'fr' ? 'pl' : 'fr', 'Cookie': `${LANGUAGE_COOKIE}=${code === 'pl' ? 'cs' : 'pl'}` }, maxRedirects: 0 })
      expect(response.status(), path).toBe(200)
      const html = await response.text()
      expect(html, path).toMatch(new RegExp(`<html[^>]*\\slang="${tag}"`))
      expect(html, path).toContain(`<title>${messages(code).glossary.title} - Wetterdienst</title>`.replaceAll('&', '&amp;'))
      expect(html, path).toContain(`<meta property="og:locale" content="${localeOf(code).ogLocale}">`)
      expect(hasCanonical(html, `${HOST}${path}`), path).toBe(true)
      // no redirect, and nothing in the answer that makes a cache keep it apart for the cookie or the header
      expect(response.headers().vary ?? '', path).not.toMatch(/accept-language|cookie/i)
    }
  })

  test('has the pages in German at `/de/...`, with the text of the page in German too', async ({ request }) => {
    const html = await (await request.get('/de/about')).text()
    expect(html).toContain('<title>Über uns - Wetterdienst</title>')
    expect(html).toMatch(/<h1[^>]*>\s*Über uns\s*</)
    expect(html).toContain('<meta property="og:locale" content="de_DE">')
    expect(html).toContain(`<meta property="og:url" content="${HOST}/de/about">`)
  })

  test('is English for a URL with no prefix, for a visitor whose cookie says German and whose browser asks for it', async ({ request }) => {
    const html = await (await request.get('/glossary', { headers: { 'Accept-Language': 'de-DE,de;q=0.9', 'Cookie': `${LANGUAGE_COOKIE}=de` }, maxRedirects: 0 })).text()
    expect(html).toMatch(/<html[^>]*\slang="en"/)
    expect(html).toContain(`<title>${messages('en').glossary.title} - Wetterdienst</title>`)
    expect(hasCanonical(html, `${HOST}/glossary`)).toBe(true)
  })

  test('answers a URL with no prefix with no redirect, for a visitor with a cookie and for a crawler', async ({ request }) => {
    for (const headers of [{} as Record<string, string>, { Cookie: `${LANGUAGE_COOKIE}=de` }, { 'Accept-Language': 'de' }, { 'User-Agent': 'Googlebot/2.1 (+http://www.google.com/bot.html)' }]) {
      const response = await request.get('/glossary', { headers, maxRedirects: 0 })
      expect(response.status(), JSON.stringify(headers)).toBe(200)
      expect(response.headers().location).toBeUndefined()
    }
    // the home page, which a language-detecting module would move first
    const home = await request.get('/', { headers: { 'Accept-Language': 'de-DE', 'Cookie': `${LANGUAGE_COOKIE}=de` }, maxRedirects: 0 })
    expect(home.status()).toBe(200)
    expect(await home.text()).toMatch(/<html[^>]*\slang="en"/)
  })

  test('has every page its own canonical, the same hreflang set on all of them, and x-default the English page', async ({ request }) => {
    for (const route of SEO_ROUTES.filter(entry => ['/about', '/methods', '/explorer', '/'].includes(entry.path))) {
      const expected = [...LOCALES.map(locale => [locale.tag, `${HOST}${localizedPath(locale.code, route.path)}`] as const), ['x-default', `${HOST}${route.path}`] as const]
      for (const { code } of LOCALES) {
        const path = localizedPath(code, route.path)
        const html = await (await request.get(path)).text()
        const links = [...html.matchAll(/<link[^>]*?rel="alternate"[^>]*?hreflang="([^"]+)"[^>]*?href="([^"]+)"/g)].map(match => [match[1]!, match[2]!] as const)
        expect(links, path).toEqual(expected)
        expect([...html.matchAll(/<link[^>]*rel="canonical"[^>]*>/g)], path).toHaveLength(1)
        expect(hasCanonical(html, `${HOST}${path}`), path).toBe(true)
      }
    }
  })

  test('has no alternates, and no language of its own, for the documentation, the widget and the settings', async ({ request }) => {
    for (const path of ['/docs', '/docs/usage/python-api', '/widget', '/settings']) {
      const html = await (await request.get(path, { headers: { 'Accept-Language': 'de' } })).text()
      expect(html, path).toMatch(/<html[^>]*\slang="en"/)
      expect(html, path).not.toContain('hreflang')
    }
    // the documentation has the one canonical, English
    expect(hasCanonical(await (await request.get('/docs/usage/python-api')).text(), `${HOST}/docs/usage/python-api`)).toBe(true)
  })

  test('has no page of the documentation and the widget at a prefix', async ({ request }) => {
    for (const path of ['/de/docs', '/de/docs/usage/python-api', '/fr/widget', '/en/about', '/xx/about']) {
      const response = await request.get(path, { maxRedirects: 0 })
      expect(response.status(), path).toBe(404)
    }
  })
})

test.describe('the links of a page', () => {
  for (const { code } of OTHERS) {
    test(`in ${code} lead to pages in ${code}, whatever is not a page of each language aside`, async ({ request }) => {
      const checked: string[] = []
      for (const page of ['/', ...PAGES]) {
        const path = localizedPath(code, page)
        const response = await request.get(path)
        expect(response.status(), path).toBe(200)
        const links = internalLinks(await response.text())
        // a page has its header, its tab bar and its footer, which are links to the pages of the app
        expect(links.length, path).toBeGreaterThan(10)
        for (const href of links) {
          if (NEVER_PREFIXED.test(href))
            continue
          expect(href === `/${code}` || href.startsWith(`/${code}/`) || href.startsWith(`/${code}?`) || href.startsWith(`/${code}#`), `${path} links to ${href}`).toBe(true)
        }
        checked.push(...links)
      }
      // the pages link on to each other: the home page's tool tiles are among them
      expect(checked).toContain(`/${code}/explorer`)
    })
  }

  test('in English lead to the pages with no prefix, the documentation among them', async ({ request }) => {
    for (const page of ['/', ...PAGES]) {
      const links = internalLinks(await (await request.get(page)).text())
      expect(links.length, page).toBeGreaterThan(10)
      for (const href of links)
        expect(OTHERS.some(locale => href === `/${locale.code}` || href.startsWith(`/${locale.code}/`)), `${page} links to ${href}`).toBe(false)
      expect(links, page).toContain('/docs')
    }
  })

  test('of the intro of a tool, a link into the app, are in the language of the page too', async ({ request }) => {
    const html = await (await request.get('/de/explorer')).text()
    const intro = html.slice(html.indexOf('data-testid="tool-about"'))
    const links = internalLinks(intro).filter(href => !NEVER_PREFIXED.test(href))
    expect(links.length).toBeGreaterThan(0)
    for (const href of links)
      expect(href, href).toMatch(/^\/de(?:[/?#]|$)/)
  })
})

test.describe('the files and routes that are no page of a language', () => {
  const FILES: Array<[string, RegExp?]> = [
    ['/robots.txt', /Sitemap:/],
    ['/sitemap.xml', /<urlset/],
    ['/llms.txt'],
    ['/docs/usage/python-api.md', /^#/m],
    ['/docs/rest-api/reference', /swagger/i],
    ['/third-party-licenses.txt'],
  ]
  for (const [path, body] of FILES) {
    test(`${path} is answered as it was, with no prefix`, async ({ request }) => {
      const response = await request.get(path, { headers: { 'Accept-Language': 'de', 'Cookie': `${LANGUAGE_COOKIE}=de` }, maxRedirects: 0 })
      expect(response.status()).toBe(200)
      if (body)
        expect(await response.text()).toMatch(body)
    })
  }

  test('have no copy at a prefix', async ({ request }) => {
    for (const path of ['/de/robots.txt', '/de/sitemap.xml', '/de/llms.txt', '/de/openapi.json'])
      expect((await request.get(path, { maxRedirects: 0 })).status(), path).toBe(404)
  })

  test('the old addresses of Read the Docs still lead to the page of the documentation', async ({ request }) => {
    const moved = await request.get('/docs/usage/restapi.html', { maxRedirects: 0 })
    expect(moved.status()).toBe(301)
    expect(moved.headers().location).toBe('/docs/usage/restapi')
    const index = await request.get('/docs/genindex.html', { maxRedirects: 0 })
    expect(index.status()).toBe(301)
    expect(index.headers().location).toMatch(/^\/docs/)
  })

  test('the API answers the app\'s calls as it did', async ({ request }) => {
    const response = await request.get('/api/version', { maxRedirects: 0 })
    // no backend in the suite's own server: an answer of the proxy, not a page of the app and not a redirect
    expect(response.headers()['content-type'] ?? '').not.toContain('text/html')
    expect(response.status()).not.toBe(301)
    expect(response.status()).not.toBe(302)
  })
})

test.describe('the sitemap', () => {
  test('lists every language of every page with the alternates, and the documentation once', async ({ request }) => {
    const xml = await (await request.get('/sitemap.xml')).text()
    const urls = [...xml.matchAll(/<url><loc>([^<]+)<\/loc>(?:<lastmod>[^<]+<\/lastmod>)?((?:<xhtml:link [^>]*\/>)*)<\/url>/g)]
      .map(match => ({ loc: match[1]!, links: [...match[2]!.matchAll(/<xhtml:link rel="alternate" hreflang="([^"]+)" href="([^"]+)"\/>/g)].map(link => [link[1]!, link[2]!] as const) }))
    expect(xml).toContain('xmlns:xhtml="http://www.w3.org/1999/xhtml"')

    const withLanguages = urls.filter(url => url.links.length > 0)
    const docs = urls.filter(url => url.links.length === 0)
    // every page that is in the index is there in every language, once
    expect(withLanguages.length % LOCALES.length).toBe(0)
    expect(withLanguages.length / LOCALES.length).toBeGreaterThanOrEqual(SEO_ROUTES.length)
    expect(new Set(urls.map(url => url.loc)).size).toBe(urls.length)
    for (const route of SEO_ROUTES) {
      for (const { code } of LOCALES) {
        const url = withLanguages.find(entry => entry.loc === `${HOST}${localizedPath(code, route.path)}`)
        expect(url, `${code} ${route.path}`).toBeDefined()
        expect(url!.links).toHaveLength(LOCALES.length + 1)
        expect(url!.links).toContainEqual(['x-default', `${HOST}${route.path}`])
        expect(url!.links).toContainEqual([localeOf(code).tag, url!.loc])
      }
    }
    // the documentation is English: one URL, none at a prefix
    expect(docs.length).toBeGreaterThan(0)
    expect(docs.every(url => url.loc === `${HOST}/docs` || url.loc.startsWith(`${HOST}/docs/`))).toBe(true)
    expect(urls.some(url => url.loc.includes('/docs') && /\/[a-z]{2}(?:-hh)?\/docs/.test(url.loc))).toBe(false)
    expect(xml).not.toMatch(/<loc>https:\/\/wetterdienst\.eobs\.org(?:\/[a-z-]+)?\/(?:widget|settings)<\/loc>/)
  })
})

/** Picks a language in the picker of the header: its popover stays open after a pick, so it is opened only where it is not */
async function pickInHeader(page: Page, from: string, name: string) {
  const picker = page.getByRole('combobox', { name: messages(from).settings.language })
  if (!await picker.isVisible())
    await page.getByRole('button', { name: messages(from).common.settings }).click()
  await picker.click()
  await page.getByRole('option', { name }).click()
}

test.describe('the picker', () => {
  test('changes the URL, and the language is remembered for the next visit', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/glossary')
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')

    // the picker of the header, on a page of the app
    await pickInHeader(page, 'en', 'Deutsch')
    await expect(page).toHaveURL(/\/de\/glossary$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await expect(page.getByRole('heading', { level: 1 }).first()).toHaveText(messages('de').glossary.title)
    expect((await context.cookies()).find(cookie => cookie.name === LANGUAGE_COOKIE)?.value).toBe('de')

    // back to English: the URL with no prefix, and the cookie says so
    await pickInHeader(page, 'de', 'English')
    await expect(page).toHaveURL(/\/glossary$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')
    expect((await context.cookies()).find(cookie => cookie.name === LANGUAGE_COOKIE)?.value).toBe('en')
  })

  test('on the settings page too, with its query and anchor kept, and the choice is shown to the next visit', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/settings?x=1#bar')
    await page.getByRole('combobox').first().click()
    await page.getByRole('option', { name: 'Français' }).click()
    await expect(page).toHaveURL(/\/fr\/settings\?x=1#bar$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'fr')

    // the next visit, to the page with no prefix: the remembered language is shown, at its URL
    await page.goto('/settings')
    await expect(page).toHaveURL(/\/fr\/settings$/)
    await expect(page.getByRole('heading', { level: 1 }).first()).toHaveText(messages('fr').settings.title)
  })

  test('keeps the page, its state and the focus: the same page in another language is not made anew', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/settings')
    const entries = await page.evaluate(() => {
      ;(document.querySelector('main h1') as HTMLElement & { __kept?: boolean }).__kept = true
      return history.length
    })
    await page.getByRole('combobox').first().click()
    await page.getByRole('option', { name: 'Français' }).click()
    await expect(page).toHaveURL(/\/fr\/settings$/)
    // the page in the language replaced the one in the history
    expect(await page.evaluate(() => history.length)).toBe(entries)
    await expect(page.locator('html')).toHaveAttribute('lang', 'fr')
    // the element of the page before the pick is the one after it
    expect(await page.evaluate(() => (document.querySelector('main h1') as HTMLElement & { __kept?: boolean }).__kept)).toBe(true)
    await expect(page.getByRole('combobox').first()).toBeFocused()
  })

  test('keeps the place on the page: the same page in another language is not scrolled to the top', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/methods')
    await page.evaluate(() => window.scrollTo(0, 900))
    const before = await page.evaluate(() => window.scrollY)
    expect(before).toBeGreaterThan(300)
    // the picker's move, from where the reader is (the header's menu is not on screen so far down)
    await page.evaluate(() => (window as unknown as { useNuxtApp: () => { $i18n: { setLocale: (code: string) => Promise<void> } } }).useNuxtApp().$i18n.setLocale('de'))
    await expect(page).toHaveURL(/\/de\/methods$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await page.waitForTimeout(500)
    expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(before - 50)
    // and another page is scrolled to its top as ever
    await page.goto('/de/methods')
    await page.evaluate(() => window.scrollTo(0, 900))
    await page.evaluate(() => (window as unknown as { useNuxtApp: () => { $router: { push: (to: string) => Promise<unknown> } } }).useNuxtApp().$router.push('/de/about'))
    await expect(page).toHaveURL(/\/de\/about$/)
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0)
  })

  test('is the language of the dialect `de-hh`, which is `nds` in the page and has the prefix `/de-hh`', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/glossary')
    await pickInHeader(page, 'en', 'Hamburgisch')
    await expect(page).toHaveURL(/\/de-hh\/glossary$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'nds')
  })
})

test.describe('a remembered language', () => {
  test('takes the visitor from the URL with no prefix to the language\'s URL before the app starts, with one replace and no loop, while the server\'s page stays English', async ({ page, context, baseURL, request }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])

    // what the server sends for this visitor: English, as for anyone, with the script that takes the visitor on
    const raw = await (await request.get('/glossary', { headers: { Cookie: `${LANGUAGE_COOKIE}=de` }, maxRedirects: 0 })).text()
    expect(raw).toMatch(/<html[^>]*\slang="en"/)
    expect(raw).toContain(`<title>${messages('en').glossary.title} - Wetterdienst</title>`)
    expect(raw).toContain(languageMoveScript())

    const documents: string[] = []
    page.on('request', (made) => {
      if (made.resourceType() === 'document')
        documents.push(new URL(made.url()).pathname + new URL(made.url()).search)
    })
    await page.goto('/glossary?topic=temperature#top')
    await expect(page).toHaveURL(/\/de\/glossary\?topic=temperature#top$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await expect(page.getByRole('heading', { level: 1 }).first()).toHaveText(messages('de').glossary.title)
    // the page the app drew is the German one, and the address was replaced once
    await page.waitForTimeout(500)
    expect(documents).toEqual(['/glossary?topic=temperature', '/de/glossary?topic=temperature'])
    // the pick is still the pick
    expect((await context.cookies()).find(cookie => cookie.name === LANGUAGE_COOKIE)?.value).toBe('de')
  })

  test('takes the home page to `/de`, and a page of a provider with it', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    await page.goto('/')
    await expect(page).toHaveURL(/\/de$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await page.goto('/providers/dwd')
    await expect(page).toHaveURL(/\/de\/providers\/dwd$/)
  })

  test('does nothing for a cookie that names no language of the app, or English', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    for (const value of ['xx', 'en', 'DE', 'de%2Fx']) {
      await context.addCookies([{ name: LANGUAGE_COOKIE, value, url: baseURL! }])
      const documents: string[] = []
      const record = (made: { resourceType: () => string, url: () => string }) => made.resourceType() === 'document' && documents.push(new URL(made.url()).pathname)
      page.on('request', record)
      await page.goto('/glossary')
      await expect(page.locator('html')).toHaveAttribute('lang', 'en')
      await page.waitForTimeout(300)
      await expect(page, value).toHaveURL(/\/glossary$/)
      expect(documents, value).toEqual(['/glossary'])
      page.off('request', record)
    }
  })

  test('leaves the documentation, the widget, the files and an address that is no page as they are, whatever the pick', async ({ page, context, baseURL, request }) => {
    await mockBackend(page, baseURL!)
    await stubDocsPicture(page)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    for (const path of ['/docs', '/docs/usage/python-api', '/widget', '/nothing-here']) {
      const raw = await (await request.get(path, { headers: { Cookie: `${LANGUAGE_COOKIE}=de` }, maxRedirects: 0 })).text()
      expect(raw, path).not.toContain(languageMoveScript())
      await page.goto(path)
      await page.waitForTimeout(300)
      expect(new URL(page.url()).pathname, path).toBe(path)
    }
    for (const path of ['/sitemap.xml', '/robots.txt', '/llms.txt', '/docs/usage/python-api.md']) {
      const response = await request.get(path, { headers: { Cookie: `${LANGUAGE_COOKIE}=de` }, maxRedirects: 0 })
      expect(response.status(), path).toBe(200)
      expect(await response.text(), path).not.toContain(languageMoveScript())
    }
    // a prefixed address that has no twin (a 404) is left where it is and in the language of its address, whatever the pick: the page around the documentation does not
    // show it in the pick's language, or send it elsewhere
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'pl', url: baseURL! }])
    for (const [path, lang] of [['/de/docs/usage', 'de'], ['/fr/widget', 'fr']] as const) {
      await page.goto(path)
      // (the language of the page around the documentation is set a moment after the page is up: the time is for it to be set, if it were)
      await page.waitForTimeout(1500)
      expect(new URL(page.url()).pathname, path).toBe(path)
      await expect(page.locator('html'), path).toHaveAttribute('lang', lang)
    }
    // and an address with a prefix is never sent with the script, so it cannot run twice
    expect(await (await request.get('/de/glossary')).text()).not.toContain(languageMoveScript())
  })

  test('takes a reader of a 404 who picked a language to the home page in it: the link is a full load, which the script of the head moves', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    // a 404 is not moved (it is no page), so it is in English; its link to the home page is
    await page.goto('/nothing-here')
    await expect(page.getByRole('link', { name: messages('en').notFound.home })).toBeVisible()
    await page.getByRole('link', { name: messages('en').notFound.home }).click()
    await expect(page).toHaveURL(/\/de$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
  })

  test('is run under the content security policy: the element has the nonce of the response, and the policy allows no inline script without it', async ({ request }) => {
    const response = await request.get('/glossary')
    const html = await response.text()
    const nonce = /<script nonce="([^"]+)">\(function\(\)\{try\{var m=/.exec(html)?.[1]
    expect(nonce, 'the script has a nonce').toBeTruthy()
    const policy = response.headers()['content-security-policy'] ?? ''
    expect(policy).toContain(`'nonce-${nonce}'`)
    expect(policy.match(/script-src[^;]*/)?.[0]).not.toContain('unsafe-inline')
  })

  test('does not move a URL that names a language, and does not change the pick', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    await page.goto('/fr/glossary')
    await expect(page.locator('html')).toHaveAttribute('lang', 'fr')
    await page.waitForTimeout(500)
    await expect(page).toHaveURL(/\/fr\/glossary$/)
    expect((await context.cookies()).find(cookie => cookie.name === LANGUAGE_COOKIE)?.value).toBe('de')
  })

  test('is not guessed from the cookie the module wrote before: an old `wd_lang=de` moves nobody and is expired', async ({ page, context, baseURL, request }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: 'wd_lang', value: 'de', url: baseURL! }])
    // the server never read it
    const raw = await (await request.get('/glossary', { headers: { Cookie: 'wd_lang=de' }, maxRedirects: 0 })).text()
    expect(raw).toMatch(/<html[^>]*\slang="en"/)

    await page.goto('/glossary')
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')
    await page.waitForTimeout(500)
    await expect(page).toHaveURL(/\/glossary$/)
    // the old cookie is gone, and no pick was made in its place
    const cookies = await context.cookies()
    expect(cookies.find(cookie => cookie.name === 'wd_lang')).toBeUndefined()
    expect(cookies.find(cookie => cookie.name === LANGUAGE_COOKIE)).toBeUndefined()
  })

  test('is not written by a page that is only opened in a language: a link someone shared leaves no pick behind', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/de/glossary')
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await page.goto('/pl/about')
    await expect(page.locator('html')).toHaveAttribute('lang', 'pl')
    expect((await context.cookies()).find(cookie => cookie.name === LANGUAGE_COOKIE)).toBeUndefined()
    // and with no pick nothing moves: the URL with no prefix is English
    await page.goto('/glossary')
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')
    await expect(page).toHaveURL(/\/glossary$/)
  })

  test('is not guessed from the browser: a browser that asks for German is shown English at a URL with no prefix', async ({ page, baseURL, browser }) => {
    const context = await browser.newContext({ locale: 'de-DE', baseURL })
    const german = await context.newPage()
    await mockBackend(german, baseURL!)
    await german.goto('/glossary')
    await expect(german.locator('html')).toHaveAttribute('lang', 'en')
    await german.waitForTimeout(500)
    await expect(german).toHaveURL(/\/glossary$/)
    await context.close()
    expect(page).toBeDefined()
  })

  test('keeps the documentation at its URL and shows the page around it in the language', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    await page.goto('/docs/usage/python-api')
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await expect(page).toHaveURL(/\/docs\/usage\/python-api$/)
    // the link of the header to a page of the app is in the language
    await expect(page.locator('header').first().getByRole('link', { name: messages('de').shell.openApp }).first()).toHaveAttribute('href', '/de')
  })

  test('moves the widget\'s language, and not its URL', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    // the language is there before the first render: what the widget draws is never English (the shell is sent with `lang="en"`, which the app sets only if it differs,
    // so the text of every state the page passes through is recorded, not the attribute)
    await page.addInitScript(() => {
      const seen: string[] = []
      ;(window as unknown as { __texts: string[] }).__texts = seen
      new MutationObserver(() => seen.push(document.body?.textContent ?? '')).observe(document, { subtree: true, childList: true, characterData: true })
    })
    await page.goto('/widget')
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await expect(page.getByText(messages('de').meteogram.title).first()).toBeVisible()
    const texts = await page.evaluate(() => (window as unknown as { __texts: string[] }).__texts)
    expect(texts.some(text => text.includes(messages('de').meteogram.title)), 'it was drawn in German').toBe(true)
    expect(texts.filter(text => text.includes(messages('en').meteogram.title)), 'and never in English').toEqual([])
    await expect(page).toHaveURL(/\/widget$/)
  })
})

test.describe('the links of the page the browser draws', () => {
  test('lead to the language of the page, after a client-side navigation as well', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/de/about')
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await page.locator('header').first().getByRole('link', { name: messages('de').nav.explorer }).first().click()
    await expect(page).toHaveURL(/\/de\/explorer(?:\?|$)/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    // the logo is the home page of the language
    await page.getByRole('link', { name: 'Wetterdienst' }).first().click()
    await expect(page).toHaveURL(/\/de$/)
    // no link of a page of the app in the document leads to another language than the page's
    const hrefs = await page.locator('a[href^="/"]').evaluateAll(links => links.map(link => link.getAttribute('href') ?? ''))
    for (const href of hrefs.filter(href => !NEVER_PREFIXED.test(href) && !href.startsWith('/_')))
      expect(href, href).toMatch(/^\/de(?:[/?#]|$)/)
  })
})
