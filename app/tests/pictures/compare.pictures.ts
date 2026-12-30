import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend } from './recording'
import { between, bottomOf, eachScreen, padded, rendered, shot, under } from './shots'

// The pictures of `docs/web-app/compare.md`: Hamburg-Fuhlsbüttel, München-Stadt and the Zugspitze (DWD stations 01975, 03379 and 05792) over 1991 to 2020.
// A series of the recording holds its monthly values in order, from January of the first year

const RECORDED = recorded('compare')
const FIRST_YEAR = 1991

function statistics() {
  const series = RECORDED.statistics.series.map(({ values, ...series }: { values: (number | null)[] }) => ({
    ...series,
    groups: values.map((mean, index) => {
      const complete = mean !== null
      return { year: FIRST_YEAR + Math.floor(index / 12), month: index % 12 + 1, mean, searched: complete ? 1 : 0, expected: 1, complete }
    }),
  }))
  return { ...RECORDED.statistics, series }
}

function answers(path: string) {
  if (path === 'stations')
    return RECORDED.stations
  if (path === 'statistics')
    return statistics()
}

const SIDES = ['01975', '03379', '05792'].map(id => `side=dwd/observation/${id}`).join('&')

eachScreen(({ theme, screen, viewport }) => {
  test('the comparison', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.goto(`/compare?${SIDES}`)
    const table = page.getByTestId('compare-reference')
    await expect(page.getByTestId('compare-charts').locator('svg').first()).toBeVisible()
    await rendered(page, backend)

    // the result, from the stations compared to the frost days: the summer days below would show a difference of rounded figures that looks off by one
    if (screen === 'narrow')
      await page.setViewportSize({ width: viewport.width, height: 704 })
    const honesty = page.getByTestId('compare-honesty')
    await under(honesty, screen === 'narrow' ? 60 : 72)
    await rendered(page, backend)
    const end = await bottomOf(page.getByTestId('compare-row-frostDays'))
    await shot(page, 'compare', `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: screen === 'narrow' ? 704 : Math.min(end, viewport.height) })

    // the parts the steps show, taken on the narrow layout alone: the page shows them small
    if (screen === 'narrow') {
      await page.setViewportSize({ width: viewport.width, height: 1400 })
      const add = page.getByTestId('compare-add')
      const first = page.getByTestId('compare-side-a')
      await first.scrollIntoViewIfNeeded()
      await page.evaluate(() => window.scrollTo(0, 0))
      await rendered(page, backend)
      await shot(page, 'compare', `sides-${theme}`, padded(await between(first, add), 12))

      const years = page.getByRole('group', { name: 'Years' })
      await years.scrollIntoViewIfNeeded()
      await shot(page, 'compare', `years-${theme}`, padded(await between(years, years), 12))

      const chart = page.getByTestId('compare-chart-temperatureMean')
      await under(table, 70)
      await rendered(page, backend)
      // down to the fourth measure: the others follow in the same form
      await shot(page, 'compare', `table-${theme}`, padded(await between(table, page.getByTestId('compare-row-precipitation')), 8))

      await under(chart, 70)
      await rendered(page, backend)
      // down to the chart's axis: the values as a table stay folded below it
      await shot(page, 'compare', `chart-${theme}`, padded(await between(chart, chart.locator('svg').last()), 8))
    }
    expect(backend.unanswered).toEqual([])
  })
})
