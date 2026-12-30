import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend, unpacked } from './recording'
import { between, bottomOf, eachScreen, padded, rendered, shot, under } from './shots'

// The pictures of `docs/web-app/ask-the-weather.md`: will it rain tomorrow at DWD's station Hamburg-Fuhlsbüttel, asked
// on 29 December 2026. The place is a weather station, no one's home

const RECORDED = recorded('ask')

function answers(path: string, query: URLSearchParams) {
  if (path === 'stations')
    return query.get('network') === 'mosmix' ? RECORDED.forecastStation : RECORDED.station
  if (path === 'values')
    return unpacked(RECORDED.values)
}

eachScreen(({ theme, screen, viewport }) => {
  test('Ask the weather', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.setViewportSize({ width: viewport.width, height: 1800 })
    await page.goto('/?ask=rain&place=01975')
    const ask = page.getByTestId('ask')
    const answer = page.getByTestId('answer')
    await expect(answer.getByText('Yes, rain is likely.', { exact: true }).first()).toBeVisible()
    await rendered(page, backend)

    if (screen === 'narrow') {
      const questions = page.getByTestId('questions')
      await under(ask, 80)
      await shot(page, 'ask-the-weather', `questions-${theme}`, padded(await between(ask, questions), 14))
    }

    // the top picture: the header and the answer
    await under(answer, screen === 'narrow' ? 60 : 80)
    await rendered(page, backend)
    await shot(page, 'ask-the-weather', `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: await bottomOf(answer) + 10 })
    expect(backend.unanswered).toEqual([])
  })
})
