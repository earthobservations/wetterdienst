import { expect, test } from '@playwright/test'
import { isLocalizedPath, localizedPath } from '../../shared/utils/locales'
import { mockBackend } from './accessibility/mock-backend'
import { stubDocsPicture } from './docs-picture'

// The browser takes over the server's page without changing it (GH-4668): Vue says so on the console where the markup the browser would draw is not the
// markup it was sent ("Hydration node mismatch", "Hydration completed but contains mismatches"). A development server says which node; a production build
// says it once, when it is built with the detail on (`__VUE_PROD_HYDRATION_MISMATCH_DETAILS__`, nuxt.config.ts), so this reads the messages in both. A page
// that is the server's in part (the tools are the browser's alone) is held to the same: what the server sent and what the browser draws first are one.

const PAGES = [
  '/',
  '/about',
  '/methods',
  '/glossary',
  '/measurement',
  '/providers',
  '/providers/dwd',
  '/providers/ipma',
  '/api',
  '/impressum',
  '/datenschutz',
  '/support',
  '/settings',
  '/explorer',
  '/meteogram',
  '/stripes',
  '/history',
  '/map',
  '/radar',
  '/kostra',
  '/query',
  '/docs',
  '/docs/usage/python-api',
  '/docs/web-app/explorer',
  '/docs/data/provider/dwd/observation',
]

/** How a visit may differ: the language the browser asks for, its width (a phone has the ⓘ, the tab bar and no header tabs) and what the reader chose before */
const VISITS = [
  { name: 'a wide window, English', viewport: { width: 1440, height: 900 }, language: 'en-US', locale: 'en' as const },
  // German is the pages at `/de/...` (GH-4669): the browser's language does not choose it
  { name: 'a phone, German', viewport: { width: 390, height: 800 }, language: 'de-DE', locale: 'de' as const },
]

for (const visit of VISITS) {
  test.describe(visit.name, () => {
    test.use({ viewport: visit.viewport, locale: visit.language, extraHTTPHeaders: { 'Accept-Language': visit.language } })

    for (const path of PAGES) {
      test(`${path} is taken over without a mismatch`, async ({ page, baseURL }) => {
        const messages: string[] = []
        page.on('console', (message) => {
          if (['warning', 'error'].includes(message.type()) && /hydrat|mismatch/i.test(message.text()))
            messages.push(message.text().slice(0, 400))
        })
        page.on('pageerror', error => messages.push(`pageerror: ${String(error).slice(0, 400)}`))
        await mockBackend(page, baseURL!)
        await stubDocsPicture(page)
        await page.goto(isLocalizedPath(path) ? localizedPath(visit.locale, path) : path, { waitUntil: 'load' })
        // the page has been taken over once the script has run and the requests it made have been answered
        await page.waitForLoadState('networkidle')
        await expect(page.locator('main h1').first()).toBeVisible()

        expect(messages).toEqual([])
      })
    }
  })
}

test.describe('a reader who chose something before', () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test('is shown their own order of the tools and their friendly names once the page is the browser\'s, with no mismatch', async ({ page, baseURL }) => {
    const messages: string[] = []
    page.on('console', (message) => {
      if (['warning', 'error'].includes(message.type()) && /hydrat|mismatch/i.test(message.text()))
        messages.push(message.text().slice(0, 400))
    })
    await mockBackend(page, baseURL!)
    // the settings the browser keeps: the Explorer first in the tools' order, and the raw names of the backend in place of the friendly ones
    await page.addInitScript(() => {
      localStorage.setItem('wd_settings', JSON.stringify({
        version: 2,
        friendlyLabels: false,
        tabBar: ['explorer', 'forecast', 'stripes', 'radar', 'climate', 'compare', 'history', 'map', 'kostra', 'query'],
        seededFromServer: true,
      }))
    })
    await page.goto('/about')
    await page.waitForLoadState('networkidle')

    await expect(page.locator('header nav ul li a').first()).toHaveAttribute('href', '/explorer')
    expect(messages).toEqual([])
  })
})

test.describe('a reader who picked a language before', () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test('is taken to their language before the app starts, and the page the app draws has no mismatch', async ({ page, context, baseURL }) => {
    const messages: string[] = []
    page.on('console', (message) => {
      if (['warning', 'error'].includes(message.type()) && /hydrat|mismatch/i.test(message.text()))
        messages.push(message.text().slice(0, 400))
    })
    page.on('pageerror', error => messages.push(`pageerror: ${String(error).slice(0, 400)}`))
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: 'wd_lang_pick', value: 'de', url: baseURL! }])
    // the server's English page carries the script that replaces the address with `/de/support` before the app starts (GH-4669): the app only ever draws the German one
    await page.goto('/support', { waitUntil: 'load' })
    await expect(page).toHaveURL(/\/de\/support$/)
    await page.waitForLoadState('networkidle')
    await expect(page.locator('main h1').first()).toBeVisible()

    expect(messages).toEqual([])
  })
})
