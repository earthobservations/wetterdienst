import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { copiedText, stubClipboard } from './clipboard'
import { gotoWaitsForHydration } from './hydration'

// "Get this data" (GH-4801) in the Explorer: the dialog is made by the first press (its code is a file of its own that no page load asks for), shows the request
// of the table as a link, curl, Python, a command and a citation, copies each, is used by the keyboard, gives the focus back, and fits 320 px in the longest words.
// The backend is the accessibility spec's mock.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const locale = (code: string) => JSON.parse(readFileSync(fileURLToPath(new URL(`../../i18n/locales/${code}.json`, import.meta.url)), 'utf-8'))
const PATH = '/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=temperature_air_mean_2m&mode=station&stations=00011&startDate=2020-01-01&endDate=2020-01-31'

async function showTable(page: Page, baseURL: string, language = 'en') {
  await page.context().addCookies([{ name: 'wd_lang_pick', value: language, url: baseURL }])
  await mockBackend(page, baseURL)
  await page.goto(PATH)
  // Show scrolls smoothly to its answer unless less motion is asked for, and a press on what is in the result can be lost during the scroll (GH-5306)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.getByRole('button', { name: locale(language).common.fetch, exact: true }).click()
  await expect(page.getByRole('table').first()).toBeVisible()
}

const clipboard = copiedText

test.describe('on a wide screen', () => {
  test.use({ viewport: { width: 1280, height: 900 } })
  // the clipboard is a stand-in that keeps what was written (Firefox has no permission to read the real one)
  test.beforeEach(async ({ page }) => {
    await stubClipboard(page)
  })

  test('is a lazy dialog: its code is asked for by the press and by no load', async ({ page, baseURL }) => {
    // the files of code the page asks for, read as they come: a module of the dialog has its own markup in it
    const scripts = new Map<string, Promise<string>>()
    page.on('response', (response) => {
      if (response.request().resourceType() === 'script')
        scripts.set(response.url(), response.text().catch(() => ''))
    })
    await showTable(page, baseURL!)
    await page.waitForLoadState('networkidle')
    await expect(page.getByTestId('get-data-dialog')).toHaveCount(0)
    const loaded = new Set(scripts.keys())
    // none of what the page loaded holds the dialog's markup, the snippets' writer or the citation's
    for (const code of await Promise.all(loaded.values().map(url => scripts.get(url)!))) {
      expect(code).not.toContain('get-data-dialog')
      expect(code).not.toContain('wetterdienst.provider.dwd.kostra')
      expect(code).not.toContain('@misc{')
    }
    await page.getByTestId('get-data-button').click()
    await expect(page.getByTestId('get-data-dialog')).toBeVisible()
    // the dialog's code came with the press, in a file the page had not loaded
    const arrived = [...scripts.keys()].filter(url => !loaded.has(url))
    expect(arrived.length).toBeGreaterThan(0)
    expect((await Promise.all(arrived.map(url => scripts.get(url)!))).some(code => code.includes('get-data-dialog'))).toBe(true)
  })

  test('has the five ways, with the link of the table first, and copies each of them', async ({ page, baseURL }) => {
    await showTable(page, baseURL!)
    await page.getByTestId('get-data-button').click()
    const ways = page.getByTestId('get-data-ways').getByRole('radio')
    await expect(ways).toHaveText(['Link', 'curl', 'Python', 'CLI', 'Cite'])
    const code = page.getByTestId('get-data-code').first()
    await expect(code).toContainText(`${baseURL}/api/v1/values?provider=dwd&network=observation&parameters=daily/climate_summary/temperature_air_mean_2m&`)
    await expect(code).toContainText('timestamp=2020-01-01/2020-01-31')
    await expect(code).toContainText('stations=00011')
    // the page's own `with_metadata` is not in the link
    await expect(code).not.toContainText('with_metadata')
    await page.getByTestId('get-data-copy').click()
    await expect(page.getByTestId('get-data-status')).toHaveText('Link copied')
    expect(await clipboard(page)).toBe((await code.textContent())!)

    for (const [way, snippet] of [['curl', 'curl --get'], ['Python', 'filter_by_station_id(station_id=("00011",))'], ['CLI', 'wetterdienst values']] as const) {
      await ways.filter({ hasText: way }).click()
      await expect(page.getByTestId('get-data-code').first()).toContainText(snippet)
      await page.getByTestId('get-data-copy').click()
      await expect(page.getByTestId('get-data-status')).toHaveText(`${way} copied`)
      expect(await clipboard(page)).toContain(snippet)
    }

    await ways.filter({ hasText: 'Cite' }).click()
    const [text, bibtex] = await page.getByTestId('get-data-code').allTextContents()
    expect(text).toContain('Source:')
    expect(text).toContain('Donaueschingen (Landeplatz) (00011)')
    expect(text).toContain('2020-01-01 – 2020-01-31')
    expect(bibtex).toMatch(/^@misc\{/)
    expect(bibtex).toContain('urldate = {')
  })

  test('is used by the keyboard alone: it opens by Enter, takes the focus in, holds it, and gives it back on Escape', async ({ page, baseURL }) => {
    await showTable(page, baseURL!)
    const button = page.getByTestId('get-data-button')
    await button.focus()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog')
    await expect(dialog).toBeVisible()
    await expect(dialog).toHaveAccessibleName('Get this data')
    // the focus is in the dialog, and Tab does not leave it
    for (let step = 0; step < 14; step++) {
      await page.keyboard.press('Tab')
      expect(await page.evaluate(() => Boolean(document.activeElement?.closest('[role="dialog"]')))).toBe(true)
    }
    // the ways are one stop that the arrow keys walk
    await page.getByTestId('get-data-ways').getByRole('radio').first().focus()
    await page.keyboard.press('ArrowRight')
    await expect(page.getByTestId('get-data-ways').getByRole('radio', { name: 'curl' })).toHaveAttribute('aria-checked', 'true')
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect(button).toBeFocused()
    // and again: the same dialog opens at once
    await page.keyboard.press('Enter')
    await expect(page.getByRole('dialog')).toBeVisible()
  })
})

// a phone's width, in the languages with the longest words: the dialog fits, the code scrolls in its own box and the page does not scroll sideways
for (const [language, width] of [['en', 390], ['de', 320], ['lb', 320]] as const) {
  test.describe(`on a ${width} px screen in ${language}`, () => {
    test.use({ viewport: { width, height: 700 }, hasTouch: true })

    test('fits: the code scrolls in its box, and nothing of the dialog leaves the window', async ({ page, baseURL }) => {
      await showTable(page, baseURL!, language)
      const messages = locale(language)
      const button = page.getByTestId('get-data-button')
      await button.scrollIntoViewIfNeeded()
      await expect(button).toHaveText(messages.getData.button)
      await button.click()
      const dialog = page.getByRole('dialog')
      await expect(dialog).toBeVisible()
      await expect(dialog).toHaveAccessibleName(messages.getData.title)
      for (const way of [messages.getData.tabPython, messages.getData.tabCurl, messages.getData.tabCite]) {
        await page.getByTestId('get-data-ways').getByRole('radio', { name: way }).click()
        const box = await dialog.boundingBox()
        expect(box!.x).toBeGreaterThanOrEqual(0)
        expect(box!.x + box!.width).toBeLessThanOrEqual(width)
        // every control of the dialog is inside it, and none is wider than the window
        for (const control of await dialog.locator('button, pre, p, [role="radiogroup"]').all()) {
          const at = await control.boundingBox()
          if (at)
            expect(at.x + at.width, (await control.textContent()) ?? '').toBeLessThanOrEqual(width + 0.5)
        }
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
      }
      // the Python is wider than the window: the box scrolls, and takes the focus by Tab
      await page.getByTestId('get-data-ways').getByRole('radio', { name: messages.getData.tabPython }).click()
      const code = page.getByTestId('get-data-code').first()
      expect(await code.evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true)
      // the buttons are as large as a finger
      for (const control of await dialog.locator('button').all()) {
        const at = await control.boundingBox()
        if (at)
          expect(Math.min(at.width, at.height), (await control.textContent()) ?? '').toBeGreaterThanOrEqual(24)
      }
    })

    // the Heavy rainfall has both: Share in the row of the title (GH-4786), this button under the table's point; neither makes the page scroll sideways
    test('the Heavy rainfall has Share in the title and Get this data under the point, and does not scroll sideways', async ({ page, baseURL }) => {
      const messages = locale(language)
      await page.context().addCookies([{ name: 'wd_lang_pick', value: language, url: baseURL! }])
      await mockBackend(page, baseURL!)
      await page.goto('/kostra?lat=51.9847&lon=6.5259')
      await expect(page.getByTestId('kostra-table')).toBeVisible()
      const share = page.getByTestId('share-button')
      const get = page.getByTestId('get-data-button')
      await expect(share).toHaveAccessibleName(messages.share.button)
      await expect(get).toHaveText(messages.getData.button)
      await get.scrollIntoViewIfNeeded()
      const box = await get.boundingBox()
      expect(box!.x).toBeGreaterThanOrEqual(0)
      expect(box!.x + box!.width).toBeLessThanOrEqual(width)
      // the button is placed by the page's class: it keeps its own width, it is not stretched over the section
      expect(box!.width).toBeLessThan(width - 40)
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
    })
  })
}
