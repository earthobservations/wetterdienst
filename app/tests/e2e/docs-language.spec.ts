import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { LANGUAGE_COOKIE } from '../../shared/utils/locales'
import { mockBackend } from './accessibility/mock-backend'
import { newAnnouncements, recordNewAnnouncers } from './announcer-recording'
import { gotoWaitsForHydration } from './hydration'

// The language of the documentation and of the page around it (GH-4709, GH-4716). The documentation (`/docs/**`) is English and has one URL, and the page around it
// (header, footer) follows the language the reader picked, so `<html lang>` is the pick's and the parts that are English say so (`lang="en"`, WCAG 3.1.2): the page
// with its text and its table of contents, and the sidebar. A 404 of the documentation (`/docs/typo`) is the error page of the app, whose text is the page's own
// language (its catalogue), and follows the pick as any page of the documentation does: it has no English part, so none says so. What the page says outside its own
// elements is in the language of the pick or of the title: the toast of a failed copy is the catalogue's (GH-4723), and the route announcer, which says the title
// after a navigation, is in the language of that title (GH-4724): English on a page of the documentation, whose title is English.

gotoWaitsForHydration(test)

const messages = (code: string) => JSON.parse(readFileSync(fileURLToPath(new URL(`../../i18n/locales/${code}.json`, import.meta.url)), 'utf-8'))

test.describe('a page of the documentation', () => {
  test('is sent with the page, its table of contents and the sidebar in English', async ({ request }) => {
    // the server reads neither the cookie nor `Accept-Language`: the shell is English, and what is English in it says so
    const html = await (await request.get('/docs/usage/python-api', { headers: { 'Accept-Language': 'de', 'cookie': `${LANGUAGE_COOKIE}=de` } })).text()

    expect(html).toMatch(/<html[^>]*\slang="en"/)
    // the tags are found by what they carry, whatever the order of their attributes
    const tags = html.match(/<(?:div|nav)\b[^>]*>/g) ?? []
    expect(tags.some(tag => tag.includes('data-testid="docs-sidebar"') && /\slang="en"/.test(tag)), 'the sidebar').toBe(true)
    expect(tags.some(tag => tag.includes('data-testid="docs-page"') && /\slang="en"/.test(tag)), 'the page').toBe(true)
  })

  test('has the chrome in the pick and its own parts in English', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    await page.goto('/docs/usage/python-api')
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    // the chrome is the pick's: the header and the footer have no `lang` of their own
    await expect(page.locator('header').first().getByRole('link', { name: messages('de').shell.openApp }).first()).toBeVisible()
    for (const chrome of ['header', 'footer'])
      expect(await page.locator(chrome).first().evaluate(element => element.closest('[lang]')?.getAttribute('lang')), chrome).toBe('de')
    // the parts of the documentation in the header are named in its language, and say so
    expect(await page.locator('header').getByRole('link', { name: 'API reference' }).first().evaluate(element => element.closest('[lang]')?.getAttribute('lang'))).toBe('en')

    // the parts that are English say so: the heading with the text, the table of contents, the sidebar
    const languageOf = (locator: ReturnType<typeof page.locator>) => locator.first().evaluate(element => element.closest('[lang]')?.getAttribute('lang'))
    expect(await languageOf(page.getByRole('heading', { level: 1, name: 'Python API' }))).toBe('en')
    expect(await languageOf(page.getByTestId('docs-sidebar'))).toBe('en')
    expect(await languageOf(page.getByRole('navigation', { name: 'On this page' }))).toBe('en')
    // the buttons of the page and the copy button of a code block are English too, so they say nothing foreign
    expect(await languageOf(page.getByRole('button', { name: 'Copy page' }))).toBe('en')
    // the menu of the page is in the page, not in a portal outside it, so its items are in English too
    await page.getByRole('button', { name: 'Copy page' }).click()
    expect(await languageOf(page.getByRole('menuitem', { name: 'Copy as Markdown' }))).toBe('en')
    await page.keyboard.press('Escape')
    const copyButtons = page.getByRole('button', { name: 'Copy code to clipboard' })
    await expect(copyButtons.first()).toBeVisible()
    expect(await languageOf(copyButtons)).toBe('en')
  })
})

/** The language the route announcer's live region is read in, and what it says */
async function announcement(page: Page) {
  const region = page.locator('.nuxt-route-announcer [aria-live]')
  return { language: await region.evaluate(element => element.closest('[lang]')?.getAttribute('lang')), text: (await region.textContent())?.trim() }
}

/** Goes to a page by the app's router, as a link does: a navigation of the app, not a load */
const navigate = (page: Page, to: string) => page.evaluate(path => (window as unknown as { useNuxtApp: () => { $router: { push: (to: string) => Promise<unknown> } } }).useNuxtApp().$router.push(path), to)

/**
 * Records the language the announcer's root has at each change of what its live region says: a screen reader reads the text in the language it has then, so a
 * language that is set after the text is read is the wrong one. Set up on the page that is open, so it holds the announcer that page has.
 */
async function recordAnnouncements(page: Page) {
  await page.evaluate(() => {
    const root = document.querySelector('.nuxt-route-announcer')!
    const region = root.querySelector('[aria-live]')!
    const seen: Array<{ text: string, lang: string | null }> = []
    ;(window as unknown as { heard: typeof seen }).heard = seen
    new MutationObserver(() => seen.push({ text: region.textContent ?? '', lang: root.getAttribute('lang') })).observe(region, { childList: true, characterData: true, subtree: true })
  })
}
const heard = (page: Page) => page.evaluate(() => (window as unknown as { heard: Array<{ text: string, lang: string | null }> }).heard)

test.describe('the route announcer', () => {
  test('says the title of a page of the documentation in English, and the title of another page in the pick\'s language', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de-hh', url: baseURL! }])
    await page.goto('/docs/usage/python-api')
    await expect(page.locator('html')).toHaveAttribute('lang', 'nds')
    // the title is English in the page that is in the pick's language, and so is its announcement
    await expect.poll(async () => (await announcement(page)).text).toContain(await page.title())
    const docsTitle = await page.title()
    expect(await announcement(page)).toEqual({ language: 'en', text: docsTitle })

    // what the live region says is read in the language it has when its text changes, so the language is recorded at each change of the text: it must not lag behind
    await page.evaluate(() => {
      const root = document.querySelector('.nuxt-route-announcer')!
      const region = root.querySelector('[aria-live]')!
      const seen: Array<{ text: string, lang: string | null }> = []
      ;(window as unknown as { announced: typeof seen }).announced = seen
      new MutationObserver(() => seen.push({ text: region.textContent ?? '', lang: root.getAttribute('lang') })).observe(region, { childList: true, characterData: true, subtree: true })
    })
    const announced = () => page.evaluate(() => (window as unknown as { announced: Array<{ text: string, lang: string | null }> }).announced)

    // a navigation within the app to a page of the pick's language: the title is that language's, and so is the announcement (the tag `nds`, not the code `de-hh`)
    await page.evaluate(() => (window as unknown as { useNuxtApp: () => { $router: { push: (to: string) => Promise<unknown> } } }).useNuxtApp().$router.push('/de-hh/glossary'))
    await expect(page).toHaveTitle(`${messages('de-hh').glossary.title} - Wetterdienst`)
    await expect.poll(async () => (await announcement(page)).text).toBe(`${messages('de-hh').glossary.title} - Wetterdienst`)
    expect((await announcement(page)).language).toBe('nds')
    expect((await announced()).filter(entry => entry.text.startsWith(messages('de-hh').glossary.title)).map(entry => entry.lang)).toEqual(['nds'])

    // and back: the documentation's is English again
    await page.evaluate(() => (window as unknown as { useNuxtApp: () => { $router: { push: (to: string) => Promise<unknown> } } }).useNuxtApp().$router.push('/docs/usage/python-api'))
    // (the language is the new page's the moment the navigation is confirmed, and the text follows with the title: the language never trails the text)
    await expect.poll(async () => (await announcement(page)).text).toBe(docsTitle)
    expect((await announcement(page)).language).toBe('en')
    const heard = await announced()
    expect(heard.map(entry => entry.lang), JSON.stringify(heard)).toEqual(['nds', 'en'])
  })

  test('says the title of a provider\'s page, which is the provider\'s English name, in English, and the catalogue\'s title of an id that is no provider in the pick\'s language (GH-4729)', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de-hh', url: baseURL! }])
    await page.goto('/de-hh/providers')
    await expect(page).toHaveTitle(`${messages('de-hh').providers.title} - Wetterdienst`)
    await recordAnnouncements(page)

    // the providers are known (the list is the one the page before asked for): the title is the provider's English name, and so is the language of its announcement
    await navigate(page, '/de-hh/providers/dwd')
    await expect(page).toHaveTitle('German Weather Service - Wetterdienst')
    await expect.poll(async () => (await announcement(page)).text).toBe('German Weather Service - Wetterdienst')
    expect((await announcement(page)).language).toBe('en')

    // an id that is no provider has the catalogue's title, which is the pick's: `nds`, not English
    await navigate(page, '/de-hh/providers/typo')
    await expect(page).not.toHaveTitle(/German Weather Service/)
    await expect.poll(async () => (await announcement(page)).text).toBe(await page.title())
    expect((await announcement(page)).text).not.toContain('German Weather Service')
    expect((await announcement(page)).language).toBe('nds')

    // and a provider again
    await navigate(page, '/de-hh/providers/aemet')
    await expect.poll(async () => (await announcement(page)).text).toBe('State Meteorological Agency of Spain - Wetterdienst')
    expect((await announcement(page)).language).toBe('en')

    // the language is never behind the text, whichever way it changes: each text was said in the language it is in
    const said = await heard(page)
    const english = (entry: { text: string }) => /German Weather Service|State Meteorological Agency/.test(entry.text)
    expect(said.filter(english).map(entry => entry.lang), JSON.stringify(said)).toEqual(['en', 'en'])
    expect(said.filter(entry => !english(entry)).map(entry => entry.lang), JSON.stringify(said)).toEqual(['nds'])
  })

  test('says the title of a provider\'s page in English on a load of it, in a page that is otherwise in the pick\'s language (GH-4729)', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de-hh', url: baseURL! }])
    await page.goto('/de-hh/providers/dwd')

    await expect(page.locator('html')).toHaveAttribute('lang', 'nds')
    await expect(page).toHaveTitle('German Weather Service - Wetterdienst')
    await expect.poll(async () => (await announcement(page)).language).toBe('en')
  })

  test('says the title of the privacy policy in the language of the policy, which is German for the German languages and English for the others', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    for (const [pick, expected] of [['fr', 'en'], ['de', 'de'], ['de-hh', 'de']] as const) {
      await context.clearCookies()
      await context.addCookies([{ name: LANGUAGE_COOKIE, value: pick, url: baseURL! }])
      await page.goto('/privacy')
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      await expect.poll(async () => (await announcement(page)).text, pick).toContain('Wetterdienst')
      expect((await announcement(page)).language, pick).toBe(expected)
    }
  })
})

test.describe('the copy of a page of the documentation that fails', () => {
  test('is told in the language of the pick, in the toast', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    await page.route('**/docs/usage/python-api.md', route => route.abort())
    await page.goto('/docs/usage/python-api')
    await page.getByRole('button', { name: 'Copy page' }).click()
    await page.getByRole('menuitem', { name: 'Copy as Markdown' }).click()

    // the toast is drawn outside the page's `lang="en"`, as the chrome is, so its words are the pick's (the screen reader announces it through a region that takes no attribute)
    const toast = page.getByText(messages('de').common.pageNotCopied)
    await expect(toast.first()).toBeVisible()
    expect(messages('de').common.pageNotCopied).not.toBe(messages('en').common.pageNotCopied)
    expect(await toast.first().evaluate(element => element.closest('[lang]')?.getAttribute('lang'))).toBe('de')
  })

  test('is told in English where nothing was picked', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.route('**/docs/usage/python-api.md', route => route.abort())
    await page.goto('/docs/usage/python-api')
    await page.getByRole('button', { name: 'Copy page' }).click()
    await page.getByRole('menuitem', { name: 'Copy as Markdown' }).click()

    await expect(page.getByText(messages('en').common.pageNotCopied).first()).toBeVisible()
  })
})

test.describe('a 404 of the documentation', () => {
  test('follows the language that was picked, and has no English part', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    await page.goto('/docs/typo')

    // the address stays, and the page is in the pick's language as the other pages of the documentation: its text is that language's catalogue, so it is not marked English
    await expect(page).toHaveURL(/\/docs\/typo$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await expect(page.getByRole('heading', { level: 1, name: messages('de').notFound.title })).toBeVisible()
    await expect(page.getByText(messages('de').notFound.text)).toBeVisible()
    // (the page's `main`: a dev server adds an element of its own that has a `lang`)
    await expect(page.locator('main[lang], main [lang]')).toHaveCount(0)
    expect(await page.getByRole('heading', { level: 1 }).evaluate(element => element.closest('[lang]')?.getAttribute('lang'))).toBe('de')
  })

  test('has the tag of the language on <html>, `nds` for the Low German of `de-hh`, not the code of the locale', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de-hh', url: baseURL! }])
    await page.goto('/docs/typo')

    await expect(page.getByRole('heading', { level: 1, name: messages('de-hh').notFound.title })).toBeVisible()
    await expect(page.locator('html')).toHaveAttribute('lang', 'nds')
  })

  test('is in English where nothing was picked', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/docs/typo')

    await expect(page).toHaveURL(/\/docs\/typo$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')
    await expect(page.getByRole('heading', { level: 1, name: messages('en').notFound.title })).toBeVisible()
  })

  // the error page replaces the app, and with it the route announcer that `app.vue` draws (GH-4731)
  test('is announced where it is reached by a navigation of the app, in the tag of the language of the pick', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de-hh', url: baseURL! }])
    await page.goto('/de-hh/glossary')
    await expect(page).toHaveTitle(`${messages('de-hh').glossary.title} - Wetterdienst`)

    await recordNewAnnouncers(page)
    await navigate(page, '/docs/typo')
    await expect(page.getByRole('heading', { level: 1, name: messages('de-hh').notFound.title })).toBeVisible()
    // a page of the app is not on the screen any more, so this is the announcer of the error page
    await expect.poll(async () => (await announcement(page)).text).toBe(`${messages('de-hh').notFound.title} - Wetterdienst`)
    expect((await announcement(page)).language).toBe('nds')
    expect(await page.locator('.nuxt-route-announcer').count()).toBe(1)

    // It never held the title of the page that was left, and it says the title of the error page once the head holds it (GH-4742)
    const heard = await newAnnouncements(page)
    expect(heard.map(entry => entry.text)).not.toContain(`${messages('de-hh').glossary.title} - Wetterdienst`)
    expect(heard.filter(entry => entry.text !== '')).toEqual([{ text: `${messages('de-hh').notFound.title} - Wetterdienst`, lang: 'nds' }])
    // and it is in the page before it says it: its text is a change of a region that is there, not its content when it is inserted
    expect(heard[0]).toEqual({ text: '', lang: 'nds' })
  })
})
