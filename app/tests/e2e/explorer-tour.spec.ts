import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { TOUR_COVERAGE, TOUR_VALUES, ZINNWALD } from '../helpers/explorer-tour-answers'
import { ApiFailure, mockBackend, STATIONS } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'
import { tourCodeAsked } from './tour-code'

// The guided tour of the Explorer (GH-5035), on a desktop's window and a phone's, with the API answered by the mock backend

gotoWaitsForHydration(test)

const en = JSON.parse(readFileSync(fileURLToPath(new URL('../../i18n/locales/en.json', import.meta.url)), 'utf-8'))

async function mockTour(page: Page, baseURL: string, broken: { values: boolean } = { values: false }) {
  await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL }])
  await mockBackend(page, baseURL, {
    coverage: () => ({ metadata: { api_version: '1', schema_version: '1', warnings: [] }, resolutions: TOUR_COVERAGE }),
    stations: () => ({ stations: [...STATIONS, ZINNWALD] }),
    values: () => broken.values ? new ApiFailure(500, 'The source did not answer') : { values: TOUR_VALUES },
  })
}

const hint = (page: Page) => page.getByTestId('tour-hint')
const next = (page: Page) => page.getByTestId('tour-next')

async function step(page: Page, at: number, title: string) {
  await expect(hint(page)).toContainText(`Step ${at} of 6`)
  await expect(hint(page).getByRole('heading', { name: title })).toBeVisible()
  await expect(next(page)).not.toHaveAttribute('aria-disabled', 'true')
}

/** The hint and the marked area do not overlap */
async function apart(page: Page) {
  await expect.poll(async () => {
    const [a, b] = await Promise.all([hint(page).boundingBox(), page.getByTestId('tour-ring').boundingBox()])
    if (!a || !b)
      return false
    return a.x >= b.x + b.width || b.x >= a.x + a.width || a.y >= b.y + b.height || b.y >= a.y + a.height
  }).toBe(true)
}

const sizes = { desktop: { width: 1280, height: 900 }, phone: { width: 390, height: 780 } }

for (const [device, viewport] of Object.entries(sizes)) {
  test.describe(`the Explorer's tour on a ${device}`, () => {
    test.use({ viewport })

    // a click was lost where the hint moved from under the pointer while the page scrolled to what a step marks
    test('keeps "Next" where it is while the page scrolls to what the step marks', async ({ page, baseURL }) => {
      await mockTour(page, baseURL!)
      await page.goto('/explorer')
      await page.getByTestId('tour-start').click()
      // a phone's sheet is at the foot of the window from the start, while the page is at its top and the tab bar in view
      if (device === 'phone') {
        await expect(hint(page)).toBeVisible()
        const sheet = (await hint(page).boundingBox())!
        expect(Math.round(sheet.y + sheet.height)).toBe(viewport.height)
      }
      const titles = ['data', 'place', 'show'].map(key => en.tour.explorer[key].title)
      for (const [at, title] of titles.entries()) {
        await step(page, at + 1, title)
        await next(page).click()
      }
      // the fourth step, the table, is further down: where "Next" is as soon as it can be pressed, and once the page has scrolled there
      const tops = await page.evaluate(() => new Promise<number[]>((resolve) => {
        const seen: number[] = []
        let last = window.scrollY
        let pressable = 0
        let still = 0
        const frame = () => {
          const button = document.querySelector('[data-testid="tour-next"]:not([aria-disabled])')
          const step4 = document.querySelector('[data-testid="tour-hint"]')?.textContent?.includes('Step 4 of')
          still = window.scrollY === last ? still + 1 : 0
          last = window.scrollY
          // the hint takes its place in the first frames of the step
          if (step4 && button && ++pressable === 3) {
            seen.push(button.getBoundingClientRect().top)
            // the wait for the end of the scroll begins here: what stood still before the step was there does not count
            still = 0
          }
          if (pressable > 3 && still > 30) {
            seen.push(button!.getBoundingClientRect().top)
            resolve(seen)
          }
          else {
            requestAnimationFrame(frame)
          }
        }
        requestAnimationFrame(frame)
      }))
      await step(page, 4, en.tour.explorer.table.title)
      expect(Math.abs(tops[1]! - tops[0]!)).toBeLessThanOrEqual(2)
    })

    test('leads through its six steps and gives the page back', async ({ page, baseURL }) => {
      await mockTour(page, baseURL!)
      const tourCode = tourCodeAsked(page)
      await page.goto('/explorer')
      const start = page.getByTestId('tour-start')
      await expect(start).toHaveCount(1)
      const address = page.url()
      // but for the colour mode, which the app notes by itself some time after the page has come
      const remembered = () => page.evaluate(() => JSON.stringify(Object.entries(window.localStorage).filter(([key]) => key !== 'nuxt-color-mode').sort()))
      await expect(page.getByTestId('tool-placeholder')).toBeVisible()
      const before = await remembered()
      // the tour is not asked for ahead of the press
      expect(tourCode).toEqual([])
      await start.click()
      await expect.poll(() => tourCode.length).toBeGreaterThan(0)

      const titles = ['data', 'place', 'show', 'table', 'chart', 'take'].map(key => en.tour.explorer[key].title)
      for (const [at, title] of titles.entries()) {
        await step(page, at + 1, title)
        await expect(hint(page)).toBeFocused()
        await apart(page)
        if (at === 3) {
          await expect(page.getByRole('cell', { name: '312', exact: true })).toBeAttached()
          await expect(hint(page).getByText(en.tour.explorer.table.swipe)).toHaveCount(device === 'phone' ? 1 : 0)
        }
        if (at === 4)
          await expect(page.getByRole('button', { name: en.dataViewer.viewChart })).toHaveAttribute('aria-pressed', 'true')
        await next(page).click()
      }
      await expect(hint(page)).toHaveCount(0)
      await expect(start).toBeFocused()
      expect(page.url()).toBe(address)
      // nothing of the example is remembered
      expect(await remembered()).toBe(before)
      await expect(page.getByTestId('tool-placeholder')).toBeVisible()
    })

    test('ends with Escape, with what was chosen still there', async ({ page, baseURL }) => {
      await mockTour(page, baseURL!)
      // Show scrolls smoothly to its answer unless less motion is asked for, and a press on what is in the result can be lost during the scroll (GH-5306)
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await page.goto('/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=00011&startDate=2020-01-01&endDate=2020-01-31')
      await page.getByRole('button', { name: en.common.fetch, exact: true }).click()
      await expect(page.getByRole('table').first()).toBeVisible()
      await page.getByRole('button', { name: en.dataViewer.viewChart }).click()
      const address = page.url()
      const history = await page.evaluate(() => window.history.length)

      await page.getByTestId('tour-start').click()
      await step(page, 1, en.tour.explorer.data.title)
      await next(page).click()
      await step(page, 2, en.tour.explorer.place.title)
      await page.keyboard.press('Escape')

      await expect(hint(page)).toHaveCount(0)
      expect(page.url()).toBe(address)
      expect(await page.evaluate(() => window.history.length)).toBe(history)
      await expect(page.getByRole('button', { name: en.dataViewer.viewChart })).toHaveAttribute('aria-pressed', 'true')
      await expect(page.getByTestId('tour-start')).toBeFocused()
    })

    test('says that the source failed, asks again on Retry and can be ended', async ({ page, baseURL }) => {
      const broken = { values: true }
      await mockTour(page, baseURL!, broken)
      await page.goto('/explorer')
      await page.getByTestId('tour-start').click()
      for (const key of ['data', 'place', 'show']) {
        await expect(hint(page).getByRole('heading', { name: en.tour.explorer[key].title })).toBeVisible()
        await expect(next(page)).not.toHaveAttribute('aria-disabled', 'true')
        await next(page).click()
      }
      await expect(page.getByTestId('tour-failure')).toContainText(en.dataViewer.fetchError)
      await expect(next(page)).toHaveAttribute('aria-disabled', 'true')
      // the hint says it, and no toast lies over the hint's buttons
      await expect(page.getByText(en.dataViewer.fetchErrorToastTitle)).toHaveCount(0)
      broken.values = false
      await page.getByTestId('tour-retry').click()
      await step(page, 4, en.tour.explorer.table.title)
      await page.getByTestId('tour-end').click()
      await expect(hint(page)).toHaveCount(0)
    })

    test('ends where the page is left', async ({ page, baseURL }) => {
      await mockTour(page, baseURL!)
      await page.goto('/map')
      await page.goto('/explorer')
      await page.getByTestId('tour-start').click()
      await step(page, 1, en.tour.explorer.data.title)
      await page.goBack()
      await expect(hint(page)).toHaveCount(0)
      await expect(page.locator('.tour-shade')).toHaveCount(0)
    })
  })
}

test.describe('what lies in the marked area', () => {
  test.use({ viewport: sizes.desktop })

  test('keeps the map of a picker remembered as one under the dimming and the hint', async ({ page, baseURL }) => {
    await mockTour(page, baseURL!)
    await page.addInitScript(() => window.localStorage.setItem('wd-station-picker', '{"explorer":"map"}'))
    await page.goto('/explorer')
    await page.getByTestId('tour-start').click()
    await step(page, 1, en.tour.explorer.data.title)
    const map = page.locator('.leaflet-container')
    await expect(map).toBeVisible()
    await map.scrollIntoViewIfNeeded()
    // what is on top at the middle of the map is the dimming or the hint
    await expect.poll(() => map.evaluate((element) => {
      const box = element.getBoundingClientRect()
      const top = document.elementFromPoint(box.left + box.width / 2, Math.min(box.top + box.height / 2, window.innerHeight - 10))
      return !!top?.closest('.guided-tour')
    })).toBe(true)
  })

  test('remembers no choice made in it', async ({ page, baseURL }) => {
    await mockTour(page, baseURL!)
    await page.goto('/explorer')
    await page.getByTestId('tour-start').click()
    await step(page, 1, en.tour.explorer.data.title)
    await next(page).click()
    await step(page, 2, en.tour.explorer.place.title)
    // by keyboard: the dimming stops the pointer alone
    const toggle = page.locator('[data-tour="place"]').getByRole('radio', { name: en.stationSelection.modeMap })
    await toggle.press('Space')
    await expect(page.locator('.leaflet-container')).toBeVisible()
    expect(await page.evaluate(() => window.localStorage.getItem('wd-station-picker'))).toBeNull()
  })

  test('opens "Get this data" at the last step, and Escape closes that alone', async ({ page, baseURL }) => {
    await mockTour(page, baseURL!)
    await page.goto('/explorer')
    await page.getByTestId('tour-start').click()
    for (const [at, key] of ['data', 'place', 'show', 'table', 'chart'].entries()) {
      await step(page, at + 1, en.tour.explorer[key].title)
      await next(page).click()
    }
    await step(page, 6, en.tour.explorer.take.title)
    await page.getByRole('button', { name: en.getData.button }).click()
    await expect(page.getByRole('dialog', { name: en.getData.title })).toBeVisible()
    await expect(hint(page)).toBeHidden()
    await page.keyboard.press('Escape')
    await expect(hint(page)).toBeVisible()
  })

  test('keeps the toast of a download off the buttons of a phone', async ({ page, baseURL }) => {
    await page.setViewportSize(sizes.phone)
    await mockTour(page, baseURL!)
    await page.goto('/explorer')
    await page.getByTestId('tour-start').click()
    for (const [at, key] of ['data', 'place', 'show', 'table', 'chart'].entries()) {
      await step(page, at + 1, en.tour.explorer[key].title)
      await next(page).click()
    }
    await step(page, 6, en.tour.explorer.take.title)
    await page.getByRole('button', { name: en.dataViewer.download, exact: true }).click()
    await page.getByRole('menuitem', { name: /CSV/ }).click()
    const toast = page.locator('.app-toast-viewport li').first()
    await expect(toast).toBeVisible()
    await expect.poll(async () => {
      const [over, under] = [await toast.boundingBox(), await hint(page).boundingBox()]
      return !!over && !!under && over.y >= 0 && over.y + over.height <= under.y
    }).toBe(true)
    // and no room is made at the foot of the page for a toast that stands at the top
    await expect.poll(() => page.evaluate(() => document.documentElement.style.getPropertyValue('--app-toast-inset'))).toBe('0px')
    await next(page).click()
    await expect(hint(page)).toHaveCount(0)
  })

  test('leaves Escape to an open list of it', async ({ page, baseURL }) => {
    await mockTour(page, baseURL!)
    await page.goto('/explorer')
    await page.getByTestId('tour-start').click()
    for (const [at, key] of ['data', 'place', 'show'].entries()) {
      await step(page, at + 1, en.tour.explorer[key].title)
      await next(page).click()
    }
    await step(page, 4, en.tour.explorer.table.title)
    const size = page.getByRole('combobox', { name: en.dataViewer.rowsPerPage })
    await size.click()
    await expect(page.getByRole('listbox')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('listbox')).toHaveCount(0)
    await expect(hint(page)).toBeVisible()
    // and the marked area is found again in a window made narrow at a later step
    await page.setViewportSize(sizes.phone)
    await expect(page.getByTestId('tour-ring')).toBeVisible()
    // the first column: the value is reached by swiping the table sideways
    await expect(page.getByRole('cell', { name: '05779', exact: true }).first()).toBeInViewport()
  })
})

test.describe('a window of one column that is no phone', () => {
  test.use({ viewport: { width: 1024, height: 768 } })

  test('scrolls what a step marks into view above the hint', async ({ page, baseURL }) => {
    await mockTour(page, baseURL!)
    await page.goto('/explorer')
    await page.getByTestId('tour-start').click()
    await step(page, 1, en.tour.explorer.data.title)
    await next(page).click()
    await step(page, 2, en.tour.explorer.place.title)
    // the dates, at the foot of the marked card
    await expect(page.locator('[data-tour="place"] input[type="date"]').last()).toBeInViewport({ ratio: 1 })
    await apart(page)
  })
})

test.describe('a window made narrow during the tour', () => {
  test.use({ viewport: sizes.desktop })

  test('keeps the hint, now as a sheet, and the step', async ({ page, baseURL }) => {
    await mockTour(page, baseURL!)
    await page.goto('/explorer')
    await page.getByTestId('tour-start').click()
    await step(page, 1, en.tour.explorer.data.title)
    await page.setViewportSize(sizes.phone)
    await expect(hint(page)).toHaveClass(/tour-sheet/)
    await step(page, 1, en.tour.explorer.data.title)
    await page.keyboard.press('Escape')
    await expect(page.locator('.tour-shade')).toHaveCount(0)
  })
})
