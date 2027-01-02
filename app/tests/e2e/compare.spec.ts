import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { localizedPath } from '../../shared/utils/locales'
import { GHCN_COMPARE_STATIONS, ghcnColumnsAnswer, ghcnStatisticsAnswer } from '../helpers/compare-answer'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The comparison of two stations (GH-4826), in a browser, with the backend answered by the accessibility spec's mock (`tests/helpers/compare-answer.ts` makes the
// statistics): the page from a link, its table and honesty block, the file, the table view, a place that stands for a station, 320 px and the keyboard.

gotoWaitsForHydration(test)
test.use({ locale: 'en-US', viewport: { width: 1280, height: 900 } })

const LINK = '/compare?side=dwd/observation/03379&side=dwd/observation/01975'

test.describe('the comparison of two stations', () => {
  test('shows the climate summary of a link, with what is compared above it and no request that is not mocked', async ({ page, baseURL }) => {
    const backend = await mockBackend(page, baseURL!)
    await page.goto(LINK)
    const table = page.getByTestId('compare-table')
    await expect(table).toBeVisible()
    await backend.idle()
    expect(backend.unanswered).toEqual([])

    // two lines stand above the table; the rest of what was compared is behind Details
    await expect(page.getByTestId('compare-brief')).toHaveText('Shared years 1991–2020: 30 of 30. A stands 504 m higher than B.')
    const details = page.getByTestId('compare-details')
    await expect(details.getByText('A: München-Stadt (station 03379), 515 m above sea level.')).toBeHidden()
    await page.getByTestId('compare-details-summary').click()
    await expect(details.getByText('A: München-Stadt (station 03379), 515 m above sea level.')).toBeVisible()
    const honesty = page.getByTestId('compare-honesty')
    await expect(honesty).toContainText('A: München-Stadt (station 03379), 515 m above sea level.')
    await expect(honesty).toContainText('B: Hamburg-Fuhlsbüttel (station 01975), 11 m above sea level.')
    await expect(honesty).toContainText('Years in which both have all twelve months: 30 of 30.')
    await expect(honesty).toContainText('not homogenised')

    // a row for each of the seven measures, in a table with a caption and headers
    await expect(table.locator('tbody tr')).toHaveCount(7)
    await expect(table.locator('caption')).toHaveText('Climate summary of München-Stadt and Hamburg-Fuhlsbüttel over the years both have')
    await expect(table.getByRole('columnheader')).toHaveCount(4)
    await expect(table.getByRole('rowheader').first()).toContainText('Air temperature, mean of the year')
    // B is colder than A in the made-up record: its difference from A is a fall, in kelvin, and a screen reader is told in words
    const difference = page.getByTestId('compare-row-temperatureMean').getByTestId('compare-cell-difference')
    await expect(difference).toContainText('-0.4')
    await expect(difference.locator('.sr-only')).toHaveText('B is 0.4 K lower than A')

    // each chart has its legend: the stations named beside a mark drawn as the chart draws its lines
    const legend = page.getByTestId('compare-chart-temperatureMean').getByTestId('compare-chart-legend')
    await expect(legend).toContainText('A München-Stadt')
    await expect(legend).toContainText('B Hamburg-Fuhlsbüttel')
    await expect(page.getByTestId('compare-chart-svg').first()).toHaveAttribute('aria-label', /A \(München-Stadt\) and B \(Hamburg-Fuhlsbüttel\)/)
    // twelve months of each measure, as a picture with its table behind it
    await expect(page.getByTestId('compare-chart-svg')).toHaveCount(7)
    await page.getByTestId('compare-chart-temperatureMean').getByRole('button', { name: 'Show as table' }).click()
    await expect(page.getByRole('region', { name: /Air temperature, mean of the month, °C: the months of the year/ })).toBeVisible()
    await expect(page.getByTestId('compare-credit')).toContainText('Source: Deutscher Wetterdienst')
  })

  test('saves the figures with what was compared, the years and the credit as comment lines', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto(LINK)
    await expect(page.getByTestId('compare-table')).toBeVisible()
    const saved = page.waitForEvent('download')
    await page.getByTestId('compare-download').click()
    const download = await saved
    expect(download.suggestedFilename()).toBe('compare_03379_01975_1991-2020.csv')
    const csv = readFileSync((await download.path())!, 'utf8')
    expect(csv.startsWith('﻿# Compare')).toBe(true)
    const comments = csv.split('\n').filter(line => line.replace('﻿', '').startsWith('# ')).join('\n')
    expect(comments).toContain('A: München-Stadt (station 03379), 515 m above sea level.')
    expect(comments).toContain('Years in which both have all twelve months: 30 of 30.')
    expect(comments).toContain('Source: Deutscher Wetterdienst')
    expect(comments).toContain('Creative Commons Attribution 4.0 International')
    expect(csv).toContain('Measure,Unit,Year or month,A,B,B - A,Shared years')
  })

  test('shows the table view in place of the charts, and keeps it in the link', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto(LINK)
    await expect(page.getByTestId('compare-table')).toBeVisible()
    await page.getByRole('radio', { name: 'Table', exact: true }).click()
    await expect(page.getByTestId('compare-chart-svg')).toHaveCount(0)
    await expect(page.getByTestId('compare-months-precipitation').locator('tbody tr')).toHaveCount(12)
    await expect(page).toHaveURL(/view=table/)
    // the link keeps the sides in their order
    const sides = new URL(page.url()).searchParams.getAll('side')
    expect(sides).toEqual(['dwd/observation/03379', 'dwd/observation/01975'])
    await page.getByTestId('compare-swap').click()
    await expect(page.getByTestId('compare-honesty')).toContainText('A: Hamburg-Fuhlsbüttel (station 01975)')
    // the address is written after the page shows the new order
    await expect.poll(() => new URL(page.url()).searchParams.getAll('side')).toEqual(['dwd/observation/01975', 'dwd/observation/03379'])
  })

  test('says what is missing for a station with a short record: dashes with the reason, not a number', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/compare?side=dwd/observation/03379&side=dwd/observation/05792')
    await expect(page.getByTestId('compare-note-temperatureMean')).toHaveText('No figure: shared years 12, at least 20 are needed.')
    await expect(page.getByTestId('compare-cell-none').first()).toContainText('No figure')
    await expect(page.getByTestId('compare-honesty')).toContainText('Years in which both have all twelve months: 12 of 30.')
  })

  test('takes a place for the station nearest to it, and names the station, its distance and its height', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!, { '_search/places': async (_url, route) => (await route.fetch()).json() })
    await page.goto('/compare?side=dwd/observation/01975')
    const side = page.getByTestId('compare-side-b')
    await side.locator('button[aria-haspopup="listbox"]').first().click()
    await page.keyboard.type(`bad tölz ${Math.random().toString(36).slice(2, 8).replace(/\d/g, 'x')}`, { delay: 20 })
    await page.getByRole('listbox').getByRole('option', { name: /^Bad Tölz.*Town/ }).first().click()
    const place = page.getByTestId('compare-place-b')
    await expect(place).toContainText('Bad Tölz')
    await expect(place.getByRole('status')).toContainText('Bad Tölz: station München-Stadt (03379)')
    await expect(page.getByTestId('compare-honesty')).toContainText('B: Bad Tölz, represented by the station München-Stadt (03379)')
    await expect(page.getByTestId('compare-honesty')).toContainText('515 m above sea level')
    const url = new URL(page.url())
    expect(url.searchParams.getAll('side')).toEqual(['dwd/observation/01975', 'dwd/observation/03379'])
    expect(url.searchParams.getAll('placeName')).toEqual(['', 'Bad Tölz'])
    // the closest stations that report have no record of 20 years of 1991-2020: the page says so, and the station in use is the closest with the years
    await expect(place.getByRole('status')).toContainText('The closer station Dietramszell (19913)')
    await expect(place.locator('[aria-current="true"]')).toContainText('München-Stadt (03379)')
  })

  test('is the same place for a link that has the place in it, without asking the search of places', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    const searched: string[] = []
    page.on('request', request => new URL(request.url()).pathname === '/_search/places' && searched.push(request.url()))
    await page.goto('/compare?side=dwd/observation/01975&side=dwd/observation/03379&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=47.7610,11.5596')
    await expect(page.getByTestId('compare-honesty')).toContainText('B: Bad Tölz, represented by the station München-Stadt (03379), 4')
    expect(searched).toEqual([])
  })

  test('fits 320 px with no sideways scroll, and its table and charts are in the page', async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 320, height: 800 })
    await mockBackend(page, baseURL!)
    await page.goto(LINK)
    await expect(page.getByTestId('compare-table')).toBeVisible()
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(overflow).toBeLessThanOrEqual(0)
  })

  test('compares a place by an estimate, chosen with the keyboard, and keeps the frost days of the station', async ({ page, baseURL }) => {
    const backend = await mockBackend(page, baseURL!)
    await page.goto('/compare?side=dwd/observation/03379&side=dwd/observation/01975&placeName=&placeName=Bad%20T%C3%B6lz&placeAt=&placeAt=47.7610,11.5596')
    await expect(page.getByTestId('compare-table')).toBeVisible()
    const way = page.getByRole('radiogroup', { name: 'How Bad Tölz is compared' })
    await expect(way.getByRole('radio', { name: 'Nearby station' })).toBeChecked()
    await way.getByRole('radio', { name: 'Nearby station' }).focus()
    const asked = page.waitForRequest(request => new URL(request.url()).pathname === '/api/interpolate')
    await page.keyboard.press('ArrowRight')
    await expect(way.getByRole('radio', { name: 'Estimate for this place' })).toBeFocused()
    expect(new URL((await asked).url()).searchParams.get('estimate_radius_smooth')).toBe('80')
    await expect(page).toHaveURL(/side=dwd\/observation\/estimate/)
    const frost = page.getByTestId('compare-row-frostDays')
    await expect(frost.getByTestId('compare-cell-b')).toHaveText('No estimate')
    await expect(frost.getByTestId('compare-cell-a')).toHaveText(/^\d+$/)
    await backend.idle()
    expect(backend.unanswered).toEqual([])
  })

  test('is operated by the keyboard: the view switch takes the arrow keys, and Swap is a button', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto(LINK)
    await expect(page.getByTestId('compare-table')).toBeVisible()
    const summary = page.getByRole('radio', { name: 'Summary', exact: true })
    await summary.focus()
    await page.keyboard.press('ArrowRight')
    await expect(page.getByRole('radio', { name: 'Table', exact: true })).toBeChecked()
    await expect(page.getByTestId('compare-chart-svg')).toHaveCount(0)
    await page.getByTestId('compare-swap').focus()
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('compare-honesty')).toContainText('A: Hamburg-Fuhlsbüttel (station 01975)')
  })

  test('is linked from the stripes of a DWD station, with the station as the first side', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/stripes?kind=temperature&station=00011')
    await page.getByRole('button', { name: 'Show', exact: true }).click()
    const link = page.getByTestId('stripes-open-compare')
    await expect(link).toBeVisible({ timeout: 30_000 })
    await expect(link).toHaveAttribute('href', '/compare?side=dwd/observation/00011')
    await expect(page.getByTestId('stripes-open-climate')).toHaveAttribute('href', '/climate?station=00011')
  })

  test('is linked from the explorer for two to four stations of DWD, all of them being sides', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    const explorer = (stations: string) => `/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&mode=station&stations=${stations}`
    await page.goto(explorer('00011,00044,00071'))
    const link = page.getByTestId('explorer-open-compare')
    await expect(link).toHaveAttribute('href', '/compare?side=dwd/observation/00011&side=dwd/observation/00044&side=dwd/observation/00071')
    // one station is nothing to compare with, five are more than the page's four
    await page.goto(explorer('00011'))
    await expect(page.getByText('Donaueschingen').first()).toBeVisible()
    await expect(page.getByTestId('explorer-open-compare')).toHaveCount(0)
    await page.goto(explorer('00011,00044,00071,00073,00091'))
    await expect(page.getByText('Alfhausen').first()).toBeVisible()
    await expect(page.getByTestId('explorer-open-compare')).toHaveCount(0)
  })
})

test.describe('the comparison of four stations (GH-4871)', () => {
  const FOUR = `${LINK}&side=dwd/observation/00433&side=dwd/observation/05792`

  test('shows them in one table and takes the differences from the side chosen, kept in the link', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto(FOUR)
    const table = page.getByTestId('compare-table')
    await expect(table.getByRole('columnheader')).toHaveCount(5)
    await page.getByTestId('compare-reference').getByRole('combobox').click()
    await page.getByRole('option', { name: 'B Hamburg-Fuhlsbüttel' }).click()
    await expect(page).toHaveURL(/ref=b/)
    await expect(table.getByRole('columnheader').nth(1)).toContainText('A − B')
  })

  test('folds a chosen side to one line on a phone, opens it again and keeps Save place inside', async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 390, height: 800 })
    await mockBackend(page, baseURL!)
    await page.goto(FOUR)
    const side = page.getByTestId('compare-side-b')
    await expect(side.getByTestId('compare-folded')).toContainText('B Hamburg-Fuhlsbüttel 11 m')
    await expect(side.getByRole('button', { name: /Save/ })).toBeHidden()
    await side.getByRole('button', { name: 'Change side B' }).click()
    await expect(side.locator('button[aria-haspopup="listbox"]').first()).toBeFocused()
    await expect(side.getByRole('button', { name: /Save/ })).toBeVisible()
    await side.getByRole('button', { name: 'Done' }).click()
    await expect(side.getByRole('button', { name: 'Change side B' })).toBeFocused()
  })

  test('folds a new side on a phone after a pick by hand', async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 390, height: 800 })
    await mockBackend(page, baseURL!)
    await page.goto('/compare?side=dwd/observation/03379')
    const side = page.getByTestId('compare-side-b')
    await side.locator('button[aria-haspopup="listbox"]').first().click()
    await page.getByRole('listbox').getByRole('option', { name: /Hamburg-Fuhlsbüttel/ }).first().click()
    await expect(side.getByRole('button', { name: 'Change side B' })).toBeFocused()
    await expect(side.getByTestId('compare-folded')).toContainText('Hamburg-Fuhlsbüttel')
  })

  test('keeps a new side open on a phone after a pick by position, so that what is told of it is read, and folds after a pick by hand', async ({ page, baseURL, context }) => {
    await context.grantPermissions(['geolocation'])
    await context.setGeolocation({ latitude: 53.63, longitude: 9.99 })
    await page.setViewportSize({ width: 390, height: 800 })
    await mockBackend(page, baseURL!)
    await page.goto('/compare?side=dwd/observation/03379')
    const side = page.getByTestId('compare-side-b')
    await side.getByRole('button', { name: 'Use my location' }).click()
    await expect(side.getByText(/Nearest station: Hamburg-Fuhlsbüttel/)).toBeVisible()
    await expect(side.getByTestId('compare-folded')).toHaveCount(0)
    await side.locator('button[aria-haspopup="listbox"]').first().click()
    await page.getByRole('listbox').getByRole('option', { name: /Berlin-Tempelhof/ }).first().click()
    await expect(side.getByTestId('compare-folded')).toContainText('Berlin-Tempelhof')
  })

  for (const language of ['en', 'de-hh', 'lb', 'pl', 'fr'] as const) {
    test(`fits 320 px in ${language}, one block for each measure`, async ({ page, baseURL }) => {
      await page.setViewportSize({ width: 320, height: 800 })
      await mockBackend(page, baseURL!)
      await page.goto(localizedPath(language, FOUR))
      await expect(page.getByTestId('compare-table').locator('tbody')).toHaveCount(7)
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
      const region = page.getByTestId('compare-table').locator('..')
      expect(await region.evaluate(element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0)
    })
  }
})

// the result in the languages whose words are the longest, at 320 px: no sideways scroll, and the table and the honesty block inside the page
for (const language of ['de', 'de-hh', 'lb', 'pl', 'cs', 'fr', 'nl'] as const) {
  test(`fits the result at 320 px in ${language}`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 320, height: 800 })
    await mockBackend(page, baseURL!)
    await page.goto(localizedPath(language, LINK))
    await expect(page.getByTestId('compare-table')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
    const box = await page.getByTestId('compare-honesty').boundingBox()
    expect(box!.x).toBeGreaterThanOrEqual(0)
    expect(box!.x + box!.width).toBeLessThanOrEqual(320)
  })
}

/** The backend's answers for the worldwide comparison (GH-5367) */
const GHCN_BACKEND = {
  '_ghcn/map-stations': () => ghcnColumnsAnswer(),
  'stations': () => ({ stations: GHCN_COMPARE_STATIONS }),
  'statistics': (url: URL) => ghcnStatisticsAnswer(Object.fromEntries(url.searchParams)),
}
const THREE_GHCN = '/compare?side=noaa/ghcn/GM000010147&side=noaa/ghcn/USW00094728&side=noaa/ghcn/JA000047662'
const FOUR_GHCN = `${THREE_GHCN}&side=noaa/ghcn/GM000010147`

test.describe('the comparison of stations worldwide', () => {
  test('shows GHCN stations from a link, with the years behind each figure and the file', async ({ page, baseURL }) => {
    const backend = await mockBackend(page, baseURL!, GHCN_BACKEND)
    await page.goto('/compare?side=noaa/ghcn/GM000010147&side=noaa/ghcn/USW00094728')
    await expect(page.getByTestId('compare-table')).toBeVisible()
    await backend.idle()
    expect(backend.unanswered).toEqual([])
    await expect(page.getByTestId('compare-ghcn-left-out')).toHaveAttribute('open', '')
    await expect(page.getByTestId('compare-note-temperatureMean')).toHaveText('No figure: no valid month for B.')
    await page.getByTestId('compare-years-behind').locator('summary').click()
    await expect(page.getByTestId('compare-years-behind').locator('tbody tr')).toHaveCount(12)
    const saved = page.waitForEvent('download')
    await page.getByTestId('compare-download').click()
    const download = await saved
    expect(download.suggestedFilename()).toBe('compare_GM000010147_USW00094728_1991-2020.csv')
    const csv = readFileSync((await download.path())!, 'utf8')
    expect(csv).toContain('NOAA National Centers for Environmental Information')
    expect(csv).toContain('Measure,Unit,Year or month,A,B,B - A,Shared years')
  })

  test('shows three stations in one table, and on a phone folds what is left out', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!, GHCN_BACKEND)
    await page.goto(THREE_GHCN)
    await expect(page.getByTestId('compare-table')).toBeVisible()
    await expect(page.getByTestId('compare-row-temperatureMax').getByTestId('compare-cell-c')).toBeVisible()
    await page.setViewportSize({ width: 320, height: 800 })
    await expect(page.getByTestId('compare-ghcn-left-out')).not.toHaveAttribute('open', '')
    await page.getByTestId('compare-years-behind').locator('summary').click()
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0)
  })

  test('takes a fourth side, which may be chosen after the others', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!, GHCN_BACKEND)
    await page.goto(FOUR_GHCN)
    // two sides with one station: nothing to compare
    await expect(page.getByTestId('compare-same')).toBeVisible()
    await page.getByTestId('compare-remove-d').click()
    await expect(page.getByTestId('compare-table')).toBeVisible()
  })
})
