import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { askHandlers } from './accessibility/ask-backend'
import { mockBackend } from './accessibility/mock-backend'
import { rankedStations } from './accessibility/place-backend'
import { gotoWaitsForHydration } from './hydration'
import { expectAtLeastPx } from './target-size'

// The Save control (GH-4793) through the running app, with the backend answered in the browser (the accessibility spec's mock): a star with a word beside the
// name of what a tool shows, one press saves and the next removes, each with a notice that has Undo, which puts the list back exactly; where the list is full
// it says so and leads to Manage; a station that stands for a saved place says "Saved"; it works by keyboard, at 320 px, and where the browser stores nothing.

gotoWaitsForHydration(test)

test.use({ locale: 'en-US', viewport: { width: 1280, height: 900 } })

async function backend(page: Page, baseURL: string) {
  return mockBackend(page, baseURL, rankedStations(askHandlers([])))
}

/** The places the browser keeps, as the app wrote them, with the default */
const kept = (page: Page) => page.evaluate(() => JSON.parse(localStorage.getItem('wd-places') ?? '{"places":[],"default":null}') as { default: string | null, places: Array<{ id: string, name: string, kind: string }> })
const keptNames = async (page: Page) => (await kept(page)).places.map(place => place.name)

/** Puts a list into the browser before the app reads it, once (a reload must not put it back) */
async function withSaved(page: Page, places: unknown[], defaultId: string | null = null) {
  await page.addInitScript(([list, chosen]) => {
    try {
      if (!localStorage.getItem('wd-places') && !sessionStorage.getItem('saved-places-seeded')) {
        localStorage.setItem('wd-places', JSON.stringify({ v: 1, default: chosen, places: list }))
        sessionStorage.setItem('saved-places-seeded', '1')
      }
    }
    catch {}
  }, [places, defaultId] as const)
}

const hamburg = { id: 'p1', kind: 'station', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.6332, longitude: 9.9881, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const tuttlingen = { id: 'p2', kind: 'town', name: 'Tuttlingen', region: 'Baden-Württemberg, Germany', latitude: 47.9847, longitude: 8.8186 }
const badToelz = { id: 'p3', kind: 'town', name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }
const town = (index: number) => ({ id: `t${index}`, kind: 'town', name: `Town ${index}`, region: null, latitude: 40 + index, longitude: 10 })

const star = (page: Page) => page.getByTestId('save-place')
/** The notice of the list: a toast of the app's own region */
const notice = (page: Page) => page.getByRole('region', { name: /Notifications/ }).locator('li[data-slot="base"]').first()

test.describe('on the forecast', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list' })))
  })

  test('saves and removes with one control, each with a notice that has Undo that puts the list back exactly', async ({ page, baseURL }) => {
    await withSaved(page, [hamburg, tuttlingen, badToelz], 'p2')
    await backend(page, baseURL!)
    await page.goto('/meteogram?station=10384')
    // BERLIN-TEMPELHOF is shown and is none of the three
    await expect(star(page)).toHaveText('Save place')
    await expect(star(page)).toHaveAttribute('aria-label', 'Save place: BERLIN-TEMPELHOF')
    await star(page).click()
    await expect(star(page)).toHaveText('Saved')
    await expect(notice(page)).toContainText('Saved: BERLIN-TEMPELHOF.')
    expect(await keptNames(page)).toEqual(['Hamburg-Fuhlsbüttel', 'Tuttlingen', 'Bad Tölz', 'BERLIN-TEMPELHOF'])

    // the second press takes it out again, and says so
    await star(page).click()
    await expect(star(page)).toHaveText('Save place')
    await expect(notice(page)).toContainText('Removed: BERLIN-TEMPELHOF.')
    expect(await keptNames(page)).toEqual(['Hamburg-Fuhlsbüttel', 'Tuttlingen', 'Bad Tölz'])

    // Undo puts it back where it was, and the notice says that, with no Undo of its own
    await notice(page).getByRole('button', { name: 'Undo' }).click()
    await expect(star(page)).toHaveText('Saved')
    await expect(notice(page)).toContainText('Put back: BERLIN-TEMPELHOF.')
    await expect(notice(page).getByRole('button', { name: 'Undo' })).toHaveCount(0)
    expect(await keptNames(page)).toEqual(['Hamburg-Fuhlsbüttel', 'Tuttlingen', 'Bad Tölz', 'BERLIN-TEMPELHOF'])
  })

  test('puts a removed entry back where it was, the default with it, from the list\'s panel', async ({ page, baseURL }) => {
    await withSaved(page, [hamburg, tuttlingen, badToelz], 'p2')
    await backend(page, baseURL!)
    await page.goto('/meteogram')
    await page.getByTestId('saved-places-manage').click()
    const panel = page.getByTestId('saved-places-panel')
    // the default is the second: remove it, and put it back
    await panel.getByRole('button', { name: 'Remove Tuttlingen' }).click()
    await expect(notice(page)).toContainText('Removed: Tuttlingen.')
    expect(await keptNames(page)).toEqual(['Hamburg-Fuhlsbüttel', 'Bad Tölz'])
    expect((await kept(page)).default).toBeNull()
    await notice(page).getByRole('button', { name: 'Undo' }).click()
    await expect(notice(page)).toContainText('Put back: Tuttlingen.')
    expect(await keptNames(page)).toEqual(['Hamburg-Fuhlsbüttel', 'Tuttlingen', 'Bad Tölz'])
    expect((await kept(page)).default).toBe('p2')
    await expect(panel.getByRole('button', { name: 'Tuttlingen is the default' })).toHaveAttribute('aria-pressed', 'true')
  })

  test('is saved, and says so, for a station that is the same site as a saved station of another network', async ({ page, baseURL }) => {
    // the forecast's point of Hamburg-Fuhlsbüttel (10147) is within a kilometre of DWD's station of the entry
    await withSaved(page, [{ ...hamburg, latitude: 53.6333, longitude: 9.99 }])
    await backend(page, baseURL!)
    await page.goto('/meteogram?station=10147')
    await expect(star(page)).toHaveText('Saved')
    await expect(star(page)).toHaveAttribute('aria-label', 'Saved: Hamburg-Fuhlsbüttel')
    // the next station is another place
    await page.goto('/meteogram?station=10384')
    await expect(star(page)).toHaveText('Save place')
  })

  test('is used by the keyboard alone: Enter saves, and the Undo of the notice is reached with F8', async ({ page, baseURL }) => {
    await withSaved(page, [hamburg])
    await backend(page, baseURL!)
    await page.goto('/meteogram?station=10384')
    await star(page).focus()
    await page.keyboard.press('Enter')
    await expect(star(page)).toHaveText('Saved')
    expect(await keptNames(page)).toEqual(['Hamburg-Fuhlsbüttel', 'BERLIN-TEMPELHOF'])
    // the notice is the toast region, which F8 puts the focus in; its first stop is Undo
    await page.keyboard.press('F8')
    const undo = notice(page).getByRole('button', { name: 'Undo' })
    for (let step = 0; step < 3 && !(await undo.evaluate(element => element === document.activeElement)); step++)
      await page.keyboard.press('Tab')
    await expect(undo).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(star(page)).toHaveText('Save place')
    expect(await keptNames(page)).toEqual(['Hamburg-Fuhlsbüttel'])
    // the focus is back on the control, not lost with the button of the notice
    await expect(star(page)).toBeFocused()
  })

  test('says that the list is full, keeps nothing, and leads to Manage, which opens the panel', async ({ page, baseURL }) => {
    await withSaved(page, Array.from({ length: 10 }, (_, index) => town(index)))
    await backend(page, baseURL!)
    await page.goto('/meteogram?station=10384')
    await star(page).click()
    await expect(notice(page)).toContainText('The list is full: 10 places are saved. Remove one to save another.')
    expect(await keptNames(page)).toHaveLength(10)
    await expect(star(page)).toHaveText('Save place')
    await notice(page).getByRole('button', { name: 'Manage' }).click()
    await expect(page.getByTestId('saved-places-panel')).toBeVisible()
    await expect(page.getByTestId('saved-places-panel')).toBeFocused()
  })

  test('works where the browser keeps nothing: it saves for the visit, and says it is not kept', async ({ page, baseURL }) => {
    // a window that reads its storage and refuses every write, as a private window of an older Safari does
    await page.addInitScript(() => {
      Storage.prototype.setItem = () => {
        throw new DOMException('quota', 'QuotaExceededError')
      }
    })
    await backend(page, baseURL!)
    await page.goto('/meteogram?station=10384')
    await star(page).click()
    await expect(star(page)).toHaveText('Saved')
    await expect(notice(page)).toContainText('This browser does not let the page keep it, so it is gone when you leave the page.')
    await expect(page.getByTestId('saved-places-button')).toHaveText('Saved places (1)')
    await notice(page).getByRole('button', { name: 'Undo' }).click()
    await expect(star(page)).toHaveText('Save place')
  })
})

test.describe('at 320 px', () => {
  test.use({ viewport: { width: 320, height: 700 } })

  for (const [lang, saveWord, savedWord] of [['en', 'Save place', 'Saved'], ['de', 'Ort speichern', 'Gespeichert'], ['lb', 'Plaz späicheren', 'Gespäichert']] as const) {
    test(`is a target of 44 px that does not scroll the page sideways (${lang})`, async ({ page, baseURL }) => {
      await page.context().addCookies([{ name: 'wd_lang_pick', value: lang, url: baseURL! }])
      await backend(page, baseURL!)
      await page.goto(`${lang === 'en' ? '' : `/${lang}`}/meteogram?station=10384`)
      await expect(star(page)).toHaveText(saveWord)
      const box = (await star(page).boundingBox())!
      expectAtLeastPx(box.height, 44, 'height of the Save control')
      expectAtLeastPx(box.width, 44, 'width of the Save control')
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)
      await star(page).click()
      await expect(star(page)).toHaveText(savedWord)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)
    })
  }
})

test.describe('in the other tools', () => {
  test('Ask the weather: not offered for the app\'s start place, nor a list of none; offered for the place that is chosen', async ({ page, baseURL }) => {
    await backend(page, baseURL!)
    await page.goto('/')
    await expect(page.getByTestId('place-button')).toContainText('Kiel-Holtenau')
    await expect(star(page)).toHaveCount(0)
    await page.getByTestId('place-button').click()
    await expect(page.getByTestId('palette-manage-saved')).toHaveCount(0)
    await page.keyboard.press('Escape')

    // a place of a link is a place somebody chose
    await page.goto('/?place=00183')
    await expect(page.getByTestId('place-button')).toContainText('Arkona')
    await expect(star(page)).toHaveText('Save place')
    // it sits in the line of the place
    const line = page.getByTestId('place-button').locator('xpath=ancestor::div[1]')
    await expect(line.getByTestId('save-place')).toBeVisible()
    await star(page).click()
    await expect(star(page)).toHaveText('Saved')
    await page.getByTestId('place-button').click()
    await expect(page.getByRole('dialog').getByRole('option')).toHaveText([/Saved place, Arkona/])
    expect(await keptNames(page)).toEqual(['Arkona'])
  })

  test('the climate stripes: beside the name of the station of the stripes shown', async ({ page, baseURL }) => {
    await backend(page, baseURL!)
    await page.goto('/stripes?kind=temperature&station=00011')
    await expect(star(page)).toHaveCount(0)
    await page.getByRole('button', { name: 'Show', exact: true }).click()
    await expect(star(page)).toBeVisible()
    await expect(page.getByTestId('stripes-shown-station')).toContainText('Donaueschingen')
    await star(page).click()
    await expect(star(page)).toHaveText('Saved')
    expect(await keptNames(page)).toEqual(['Donaueschingen (Landeplatz)'])
  })

  test('the map: beside the name of the station in the panel', async ({ page, baseURL }) => {
    await backend(page, baseURL!)
    await page.goto('/map?station=10147')
    await expect(page.getByTestId('map-station-name')).toBeVisible()
    await expect(page.getByTestId('map-panel').getByTestId('save-place')).toHaveText('Save place')
    await star(page).click()
    await expect(star(page)).toHaveText('Saved')
    expect((await keptNames(page))).toHaveLength(1)
  })

  test('the full list leads from a tool that has no list to the home page, with the panel open', async ({ page, baseURL }) => {
    await withSaved(page, Array.from({ length: 10 }, (_, index) => town(index)))
    await backend(page, baseURL!)
    await page.goto('/map?station=10147')
    await star(page).click()
    await expect(notice(page)).toContainText('The list is full')
    await notice(page).getByRole('button', { name: 'Manage' }).click()
    await expect(page).toHaveURL(/\/$/)
    await expect(page.getByTestId('saved-places-panel')).toBeVisible()
  })
})
