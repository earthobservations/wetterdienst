import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { LANGUAGE_COOKIE } from '../../shared/utils/locales'
import { mockBackend } from './accessibility/mock-backend'
import { newAnnouncements, recordNewAnnouncers } from './announcer-recording'
import { gotoWaitsForHydration } from './hydration'

// An error that the app shows by `showError` after a navigation of the app (a 500, a 503) replaces `app.vue` with `error.vue`, and with it the route announcer `app.vue` draws,
// so a screen reader would be told nothing of the new page (WCAG 4.1.3, GH-4738). The error page draws one for every error: the page is Nuxt's own, English, with a title of its
// own (`500 - <status text> | Nuxt`), so the announcer is in English whatever the pick; the 404 is the app's text, in the tag of the pick (GH-4731, `docs-language.spec.ts`).

gotoWaitsForHydration(test)

const messages = (code: string) => JSON.parse(readFileSync(fileURLToPath(new URL(`../../i18n/locales/${code}.json`, import.meta.url)), 'utf-8'))

interface Announcer { language: string | null | undefined, text: string | undefined }

test.describe('an error that is shown by the app', () => {
  for (const statusCode of [500, 503]) {
    test(`a ${statusCode} is announced in English, whatever the pick, with the title of its page`, async ({ page, context, baseURL }) => {
      await mockBackend(page, baseURL!)
      await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de-hh', url: baseURL! }])
      await page.goto('/de-hh/glossary')
      await expect(page).toHaveTitle(`${messages('de-hh').glossary.title} - Wetterdienst`)
      // the announcer of the page that is on the screen is the one that is replaced
      expect(await page.locator('.nuxt-route-announcer').count()).toBe(1)

      // from here on every announcer that is drawn is recorded, with the text and language it holds at each change (GH-4742)
      await recordNewAnnouncers(page)
      // `showError` as a page of the app calls it: the error is told to the app and held in its payload, and the router is not asked to go anywhere
      await page.evaluate((code) => {
        const app = (window as unknown as { useNuxtApp: () => { callHook: (name: string, error: unknown) => Promise<void>, payload: { error?: unknown } } }).useNuxtApp()
        const error = { statusCode: code, statusMessage: 'Service problem', message: 'The service is not there', fatal: true }
        app.payload.error = error
        return app.callHook('app:error', error)
      }, statusCode)

      const title = `${statusCode} - Service problem | Nuxt`
      await expect(page.getByRole('heading', { level: 2, name: 'Service problem' })).toBeVisible()
      await expect(page).toHaveTitle(title)
      // `app.vue`'s announcer has gone with the page, so this is the error page's, and there is one
      expect(await page.locator('.nuxt-route-announcer').count()).toBe(1)
      // on the announcer itself: `<html lang>` is `en` as well, so the language the region is read in would be `en` without it
      await expect(page.locator('.nuxt-route-announcer')).toHaveAttribute('lang', 'en')
      await expect.poll(async (): Promise<Announcer> => {
        const region = page.locator('.nuxt-route-announcer [aria-live]')
        return { language: await region.evaluate(element => element.closest('[lang]')?.getAttribute('lang')), text: (await region.textContent())?.trim() }
      }).toEqual({ language: 'en', text: title })
      // the page says the same: English, as the announcer
      await expect(page.locator('html')).toHaveAttribute('lang', 'en')

      // The announcer of the error page was inserted holding the title of the page that was left (`Glossar - Wetterdienst`) under the language of the error page, which a screen
      // reader that reads a region at its insertion would read in the wrong voice (GH-4742). Now it holds nothing but the title of the error page, once the head has it, and
      // never under another language than its own.
      const heard = await newAnnouncements(page)
      expect(heard.map(entry => entry.text)).not.toContain(`${messages('de-hh').glossary.title} - Wetterdienst`)
      expect(heard.filter(entry => entry.text !== '')).toEqual([{ text: title, lang: 'en' }])
      // and it is in the page before it says it: its text is a change of a region that is there, not its content when it is inserted
      expect(heard[0]).toEqual({ text: '', lang: 'en' })
    })
  }

  // a page that is loaded: the server's region is empty as the browser's first render is, so there is nothing to take over wrongly, and the title is said once the head holds it (GH-4742)
  test('a 404 that is loaded is taken over without a mismatch and says its title', async ({ page, context, baseURL }) => {
    const warnings: string[] = []
    page.on('console', (message) => {
      if (/hydration/i.test(message.text()))
        warnings.push(message.text())
    })
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de-hh', url: baseURL! }])
    await page.goto('/docs/typo')
    await expect(page.getByRole('heading', { level: 1, name: messages('de-hh').notFound.title })).toBeVisible()
    await expect(page.locator('.nuxt-route-announcer')).toHaveAttribute('lang', 'nds')
    await expect.poll(async () => (await page.locator('.nuxt-route-announcer [aria-live]').textContent())?.trim()).toBe(`${messages('de-hh').notFound.title} - Wetterdienst`)
    expect(warnings).toEqual([])
  })
})
