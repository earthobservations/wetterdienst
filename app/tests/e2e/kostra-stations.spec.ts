import type { Page } from '@playwright/test'
import type { Station } from '../../shared/types/api'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { ApiFailure, mockBackend } from './accessibility/mock-backend'

// The heavy rainfall finds the point by the name of a DWD precipitation station too (GH-4663), through the running app: the place field with its two groups,
// Photon's places (the app's own server asks the stand-in, `tests/e2e/mock-photon.mjs`) and the stations of `daily/more_precip` (the backend, here the
// accessibility spec's mock with a few stations of its own), and the stations alone with a note where the places fail. Nothing here reaches a provider.

const en = JSON.parse(readFileSync(fileURLToPath(new URL('../../i18n/locales/en.json', import.meta.url)), 'utf-8'))

function station(station_id: string, name: string, latitude: number, longitude: number, end_timestamp: string): Station {
  return { station_id, name, region: 'Hamburg', latitude, longitude, elevation: 40, start_timestamp: '1931-01-01T00:00:00+00:00', end_timestamp }
}
const RUNNING = new Date(Date.now() - 2 * 86_400_000).toISOString().replace(/T.*$/, 'T00:00:00+00:00')
const PRECIPITATION_STATIONS: Station[] = [
  station('01975', 'Hamburg-Fuhlsbüttel', 53.6332, 9.9881, RUNNING),
  station('01971', 'Hamburg-Altona', 53.577, 9.903, '1999-12-31T00:00:00+00:00'),
  station('01983', 'Hamburg-Ohlsdorf', 53.6333, 10.05, '1997-12-31T00:00:00+00:00'),
]

/** What the backend is asked for the stations by their name: the precipitation stations whose name holds the first word of the text */
const stationRequests: Array<Record<string, string>> = []

async function open(page: Page, baseURL: string, places: 'photon' | 'failing' = 'photon') {
  await page.context().addCookies([{ name: 'wd_lang', value: 'en', url: baseURL }])
  await mockBackend(page, baseURL, {
    '_search/places': places === 'photon' ? async (_url, route) => (await route.fetch()).json() : () => new ApiFailure(504, 'The place search did not answer within 4 seconds.'),
    'stations': (url) => {
      stationRequests.push(Object.fromEntries(url.searchParams))
      const name = (url.searchParams.get('name') ?? '').toLowerCase().split(' ')[0]!
      return { stations: PRECIPITATION_STATIONS.filter(found => found.name!.toLowerCase().includes(name)) }
    },
  })
  await page.goto('/kostra')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(en.kostra.title)
}

test.describe('the heavy rainfall finds a DWD station by its name', () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test('lists the places and the stations as two groups, and a station chosen is the point', async ({ page, baseURL }) => {
    stationRequests.length = 0
    await open(page, baseURL!)
    await page.getByTestId('place-field').click()
    await page.keyboard.type('hamburg', { delay: 20 })
    await expect(page.getByRole('group', { name: en.shell.placesGroup })).toBeVisible()
    const stations = page.getByRole('group', { name: en.place.stationsGroup })
    await expect(stations.getByRole('option')).toHaveCount(3)
    // a station says where it lies and its number, and a closed one when it ended
    await expect(stations.getByRole('option', { name: /Hamburg-Fuhlsbüttel/ })).toContainText('Station ID 01975')
    await expect(stations.getByRole('option', { name: /Hamburg-Altona/ })).toContainText('ended 1999')
    expect(stationRequests.at(-1)).toMatchObject({ provider: 'dwd', network: 'observation', parameters: 'daily/more_precip', name: 'hamburg' })
    await expect(page.getByTestId('place-field-note')).toHaveCount(0)
    await expect(page.getByTestId('place-field-results')).toHaveText('4 results')

    await stations.getByRole('option', { name: /Hamburg-Altona/ }).click()
    await expect(page.getByTestId('kostra-point')).toHaveText('Chosen point: DWD station Hamburg-Altona, Hamburg, ID 01971 (53.5770, 9.9030)')
    await expect(page).toHaveURL(/lat=53\.577&lon=9\.903/)
    await expect(page.getByTestId('kostra-table')).toBeVisible()
  })

  test('is a combobox that the keyboard alone operates, a station too', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await page.getByTestId('place-field').focus()
    await page.keyboard.press('Enter')
    await page.keyboard.type('hamburg', { delay: 20 })
    await expect(page.getByRole('group', { name: en.place.stationsGroup })).toBeVisible()
    // the arrow keys move through both groups (the place first, the stations after it), and Enter takes the option the focus is on
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('kostra-point')).toContainText(/Chosen point: DWD station Hamburg-\w+, Hamburg, ID 019\d\d/)
  })

  test('lists the stations alone and says the places are unavailable, where the places fail', async ({ page, baseURL }) => {
    await open(page, baseURL!, 'failing')
    await page.getByTestId('place-field').click()
    await page.keyboard.type('hamburg', { delay: 20 })
    await expect(page.getByRole('group', { name: en.place.stationsGroup }).getByRole('option')).toHaveCount(3)
    await expect(page.getByRole('group', { name: en.shell.placesGroup })).toHaveCount(0)
    await expect(page.getByTestId('place-field-note')).toHaveText(en.place.placesUnavailable)
    await expect(page.getByText(en.shell.placesFailed)).toHaveCount(0)
    await expect(page.getByTestId('place-field-results')).toHaveText(`3 results. ${en.place.placesUnavailable}`)
  })
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 800 } })

  test('has the two groups within the screen, and the page does not scroll sideways', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await page.getByTestId('place-field').click()
    await page.keyboard.type('hamburg', { delay: 20 })
    const stations = page.getByRole('group', { name: en.place.stationsGroup })
    await expect(stations.getByRole('option')).toHaveCount(3)
    const box = await stations.boundingBox()
    expect(box!.x).toBeGreaterThanOrEqual(0)
    expect(box!.x + box!.width).toBeLessThanOrEqual(390)
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
  })
})
