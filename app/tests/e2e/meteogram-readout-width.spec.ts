import type { Page, Route } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { localeOf } from '../../shared/utils/locales'
import { defaultHandlers, isSnowRequest, mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The hover readout of the chart on a phone (GH-4757): its rows are a grid of a label and a value, and a `1fr` track does not shrink below
// the longest word of its label, so that `Wahrscheinlichkeit` (de, `Wahrscheinlechkeet` in lb) widened the grid past the readout's box. The
// readout is half the chart at this width (142 px), and a word of 18 letters is about as wide as that. The station is a snow station
// (Z914) whose forecast also has the thunderstorm probability, so that the readout holds the longest labels there are (the thunderstorm
// probability and the chance of new snow), and the languages are those with the longest words.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const LANGUAGES = ['de', 'de-hh', 'lb', 'pl', 'cs']

const readout = (page: Page) => page.getByTestId('meteogram-readout')

/** The answers of the mock backend, with the probability of a thunderstorm of 40 % at every hour of the forecast */
function withThunder() {
  const defaults = defaultHandlers()
  return {
    values: async (url: URL, route: Route) => {
      const answer = await defaults.values!(url, route) as { values: Record<string, unknown>[] }
      if (isSnowRequest(url) || url.searchParams.get('network') !== 'mosmix')
        return answer
      const base = answer.values.filter(value => value.parameter === 'temperature_air_2m')
      return { values: [...answer.values, ...base.map(value => ({ ...value, parameter: 'probability_thunder_last_1h', value: 40 }))] }
    },
  }
}

for (const language of LANGUAGES) {
  test(`holds the rows of the readout in its box at 320 px in ${language}`, async ({ page, baseURL, context }) => {
    await context.addCookies([{ name: 'wd_lang_pick', value: language, url: baseURL! }])
    await page.setViewportSize({ width: 320, height: 844 })
    const backend = await mockBackend(page, baseURL!, withThunder())
    await page.goto('/meteogram?station=Z914&view=chart')
    // the page is in the language under test, whose labels are the long ones
    await expect(page.locator('html')).toHaveAttribute('lang', localeOf(language as Parameters<typeof localeOf>[0]).tag)
    await expect(page.locator('.mg-canvas[data-drawn="true"]')).toBeVisible({ timeout: 60_000 })
    await page.locator('.mg-stage').focus()
    // the hours of the snow forecast are those of the 3 hour steps: the first hour whose readout has the chance of new snow (its label holds the threshold, "> 10 cm")
    // is the one that has every row
    const chance = readout(page).locator('dt', { hasText: '>' })
    for (let i = 0; i < 6 && await chance.count() === 0; i++) {
      await page.keyboard.press('ArrowRight')
      await expect(readout(page)).toBeVisible()
    }
    await expect(chance, 'no hour of the first six has the chance of new snow').toHaveCount(1)
    // the rows that carry the longest words are in it: the chance of new snow and the thunderstorm's probability ("(1 h)"), with the clouds
    const labels = await readout(page).locator('dt').allTextContents()
    expect(labels.filter(label => label.includes('>')), `rows: ${labels.join(' | ')}`).toHaveLength(1)
    expect(labels.filter(label => label.includes('(1')), `rows: ${labels.join(' | ')}`).toHaveLength(1)
    expect(labels.length, `rows: ${labels.join(' | ')}`).toBeGreaterThanOrEqual(10)
    const fit = await readout(page).evaluate((box) => {
      // the lines of the text itself (a cell is as high as the tallest of its row)
      const linesOf = (cell: Element) => {
        const range = document.createRange()
        range.selectNodeContents(cell)
        return new Set([...range.getClientRects()].map(rect => Math.round(rect.top))).size
      }
      const grid = box.querySelector('dl')!
      const view = document.documentElement.clientWidth
      const rect = box.getBoundingClientRect()
      const scroller = document.querySelector('.mg-scroller')!.getBoundingClientRect()
      const cells = [...grid.querySelectorAll('dt, dd')].map(cell => ({
        text: cell.textContent?.trim() ?? '',
        tag: cell.tagName,
        over: cell.scrollWidth - cell.clientWidth,
        lines: linesOf(cell),
        right: cell.getBoundingClientRect().right,
      }))
      return { grid: { scroll: grid.scrollWidth, client: grid.clientWidth }, box: { left: rect.left, right: rect.right, bottom: rect.bottom, scrollerBottom: scroller.bottom, scroll: box.scrollWidth, client: box.clientWidth }, view, cells }
    })
    // the grid does not reach past its box, nor the box past the page
    expect(fit.grid.scroll, `the grid is ${fit.grid.scroll} px in ${fit.grid.client}`).toBeLessThanOrEqual(fit.grid.client)
    expect(fit.box.scroll).toBeLessThanOrEqual(fit.box.client)
    expect(fit.box.left).toBeGreaterThanOrEqual(0)
    expect(fit.box.right).toBeLessThanOrEqual(fit.view)
    // a label that wraps makes the box taller, and the chart's strip clips what is below it
    expect(fit.box.bottom, 'the readout is cut off at the bottom of the chart').toBeLessThanOrEqual(fit.box.scrollerBottom)
    for (const cell of fit.cells) {
      expect(cell.over, `${cell.text} runs out of its cell`).toBeLessThanOrEqual(0)
      expect(cell.right, `${cell.text} is right of its box`).toBeLessThanOrEqual(fit.box.right)
    }
    // the values keep their column: each is one line
    for (const cell of fit.cells.filter(entry => entry.tag === 'DD'))
      expect(cell.lines, `${cell.text} is broken`).toBe(1)
    expect(backend.unanswered).toEqual([])
  })
}
