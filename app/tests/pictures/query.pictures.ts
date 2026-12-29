import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend, unpacked } from './recording'
import { between, bottomOf, eachScreen, padded, rendered, shot, under } from './shots'

// The pictures of `docs/web-app/query.md`: the first of the page's examples, the yearly mean temperature at
// Hamburg-Fuhlsbüttel and Potsdam. The recording holds one value for each station and year, the mean of its days, which
// the query's `avg` gives back as it is

const RECORDED = recorded('query')
// the datasets are the History's, the stations the Map's
const HISTORY = recorded('history')
const MAP = recorded('map')

function answers(path: string) {
  if (path === 'values')
    return unpacked(RECORDED.values)
  return { providers: RECORDED.providers, coverage: HISTORY.coverage, stations: MAP.measured }[path]
}

eachScreen(({ theme, screen, viewport }) => {
  test('the Query page', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.setViewportSize({ width: viewport.width, height: 1800 })
    await page.goto('/query')
    const editor = page.locator('[data-tour="query-editor"]')
    const result = page.locator('[data-tour="query-result"]')
    await page.getByTestId('query-run').or(page.getByRole('button', { name: 'Run', exact: true })).first().click()
    await expect(result.getByRole('table')).toBeVisible({ timeout: 60_000 })
    // a phone's editor scrolls a long line sideways, which a picture cannot: its letters are smaller here
    if (screen === 'narrow')
      await page.addStyleTag({ content: '[data-tour="query-editor"] .cm-editor { font-size: 8.5px !important; }' })
    // the times of a recording say nothing: they are answered on this machine, in no time
    await page.addStyleTag({ content: '[data-testid="query-count"] + .query-pill { display: none; }' })
    await rendered(page, backend)

    if (screen === 'narrow') {
      await under(editor, 80)
      await shot(page, 'query', `editor-${theme}`, padded(await between(editor, editor.locator('.cm-line').last(), 8), 8))
    }

    // the top picture: the header, the query and the first rows of its result
    await under(screen === 'wide' ? page.getByRole('button', { name: 'Run', exact: true }) : result, screen === 'wide' ? 80 : 62)
    await rendered(page, backend)
    const end = await bottomOf(result.getByRole('row').nth(screen === 'wide' ? 6 : 12))
    await shot(page, 'query', `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: end })

    if (screen === 'narrow') {
      await result.getByRole('tab', { name: 'Chart' }).click()
      await expect(result.locator('[data-drawn="true"]').first()).toBeVisible()
      await rendered(page, backend)
      await under(result, 80)
      await shot(page, 'query', `chart-${theme}`, padded(await between(result, result), 8))
    }
    expect(backend.unanswered).toEqual([])
  })
})
