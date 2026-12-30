import type { Page } from '@playwright/test'
import { expect } from '@playwright/test'

/**
 * Presses Show in the Explorer and goes on to the chart of the answer. Show scrolls smoothly to what it got unless less motion is asked for, and a press on
 * the chart's button during the scroll is lost, as the button moves from under it (GH-5306): less motion is asked for until the chart is chosen, and what
 * the page was asked before is put back, for a test whose chart draws or prints differently with it.
 *
 * @param page The page of an Explorer whose selection is complete
 */
export async function showAsChart(page: Page): Promise<void> {
  const reduced = await page.evaluate(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.getByRole('button', { name: 'Show', exact: true }).click()
  await expect(page.getByRole('table').first()).toBeVisible()
  const chart = page.getByRole('button', { name: 'Show as chart', exact: true })
  await chart.click()
  await expect(chart).toHaveAttribute('aria-pressed', 'true')
  await page.emulateMedia({ reducedMotion: reduced ? 'reduce' : 'no-preference' })
}
