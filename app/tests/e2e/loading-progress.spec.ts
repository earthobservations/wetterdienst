import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The progress of a load in the Explorer (GH-5211): a slow load says how long it has taken and can be cancelled, which stops the request, leaves
// the result of before and hands the focus to Show. The backend is the accessibility spec's mock; an answer is held here by not giving it.

gotoWaitsForHydration(test)

const PATH = '/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=temperature_air_mean_2m&mode=station&stations=00011&startDate=2020-01-01&endDate=2020-01-31'

async function showTable(page: Page, baseURL: string) {
  await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL }])
  // Show scrolls smoothly to its answer unless less motion is asked for, and a press on what is in the result can be lost during the scroll (GH-5306)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await mockBackend(page, baseURL)
  await page.goto(PATH)
  await page.getByRole('button', { name: 'Show', exact: true }).click()
  await expect(page.getByRole('table').first()).toBeVisible()
}

for (const width of [1280, 320]) {
  test.describe(`${width} px wide`, () => {
    test.use({ viewport: { width, height: 900 } })

    test('a slow load is timed and can be cancelled, which leaves the result of before', async ({ page, baseURL }) => {
      await showTable(page, baseURL!)
      const rows = await page.getByRole('table').first().textContent()
      // every further answer for values is held for good
      await page.route('**/api/values?**', () => {})
      await page.getByRole('textbox', { name: /end/i }).or(page.locator('input[type="date"]').last()).first().fill('2020-01-30')
      const show = page.getByRole('button', { name: 'Show', exact: true })
      await show.click()

      const progress = page.getByTestId('loading-progress')
      await expect(progress).toContainText('Loading values of 1 station …')
      await expect(progress.getByRole('progressbar', { name: 'Loading values of 1 station …' })).toBeVisible()
      await expect(page.getByTestId('loading-cancel')).toHaveCount(0)
      await expect(page.getByTestId('loading-elapsed')).toContainText('Still loading. Time so far:', { timeout: 6000 })
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)

      const stopped = page.waitForEvent('requestfailed', request => request.url().includes('/api/values'))
      await page.getByTestId('loading-cancel').click()
      await stopped
      await expect(progress).toHaveCount(0)
      await expect(page.getByTestId('loading-live')).toHaveText('Loading cancelled.')
      await expect(show).toBeFocused()
      await expect(show).toBeEnabled()
      expect(await page.getByRole('table').first().textContent()).toBe(rows)
      await expect(page.getByTestId('selection-changed')).toContainText('Selection changed')
      await expect(page.getByText('Failed to fetch data')).toHaveCount(0)
    })
  })
}
