import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { gotoWaitsForHydration } from './hydration'

// The networks of a parameter on the glossary, and their links into the Explorer (GH-4875). Against the real backend, which answers
// all of it from its own metadata.

gotoWaitsForHydration(test)
test.use({ viewport: { width: 360, height: 780 } })

const en = JSON.parse(readFileSync(fileURLToPath(new URL('../../i18n/locales/en.json', import.meta.url)), 'utf-8'))

test('a parameter\'s networks are shown, kept in the address, and open the Explorer with it chosen', async ({ page }) => {
  await page.goto('/glossary?q=temperature_air_mean_2m')
  const entry = page.locator('#temperature_air_mean_2m')
  await entry.getByTestId('glossary-networks-toggle').click()
  await expect.poll(() => new URL(page.url()).searchParams.get('parameter')).toBe('temperature_air_mean_2m')

  const list = entry.getByTestId('glossary-networks')
  await expect(list.locator('li')).toHaveCount(5)
  await list.getByRole('button', { name: /^Show all \d+$/ }).click()
  expect(await list.locator('li').count()).toBeGreaterThan(6)
  // nothing wider than the phone
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0)

  // the address shared: the same is open
  await page.reload()
  await expect(list.locator('li')).toHaveCount(5)
  await list.getByRole('button', { name: /^Show all \d+$/ }).click()

  await entry.locator('a[href*="provider=dwd&network=observation&resolution=daily"]').click()
  await expect(page).toHaveURL(/\/explorer\?.*dataset=climate_summary/)
  await expect.poll(() => new URL(page.url()).searchParams.get('parameters')).toBe('temperature_air_mean_2m')
})

test('where several datasets have the parameter, the Explorer asks which and keeps it', async ({ page }) => {
  await page.goto('/explorer?provider=dwd&network=observation&resolution=daily&parameters=snow_depth')
  await expect(page.getByText(/is in several datasets/)).toBeVisible()
  await page.getByRole('combobox', { name: en.parameterSelection.datasetLabel }).click()
  await page.getByRole('option', { name: /water equivalent/i }).click()
  await expect.poll(() => new URL(page.url()).searchParams.get('parameters')).toBe('snow_depth')
})
