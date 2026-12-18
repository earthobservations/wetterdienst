import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The "About" panel of a tool (GH-3872, GH-4673). It is a disclosure under the header, closed until its button is pressed, and on a wide window it
// is the full width of the page's frame: the intro with its picture and its questions wants the width (it was at the measure of text, flush right
// under its button). At a phone's width the header stacks, the button is the ⓘ beside the title and the panel is the full width of the window.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const PAGES = ['/explorer', '/meteogram', '/stripes', '/history', '/map', '/radar', '/kostra', '/query']
const WIDE = [1280, 1920, 2450]
const TOLERANCE = 3

async function open(page: import('@playwright/test').Page, baseURL: string, path: string) {
  await mockBackend(page, baseURL)
  await page.goto(path)
  const button = page.locator('.page-header button[aria-expanded]:not([aria-haspopup])').first()
  await expect(button).toBeVisible({ timeout: 20_000 })
  return { button, panel: page.locator('.page-about') }
}

for (const path of PAGES) {
  for (const width of WIDE) {
    test(`${path} at ${width}px: the About panel is closed, opens under the header and is as wide as the page's frame`, async ({ page, baseURL }) => {
      await page.setViewportSize({ width, height: 900 })
      const { button, panel } = await open(page, baseURL!, path)
      // closed by default: the panel is in the page and hidden (GH-4668), and the button says so
      await expect(button).toHaveAttribute('aria-expanded', 'false')
      await expect(panel).toBeHidden()

      await button.click()
      await expect(panel).toBeVisible()
      await expect(button).toHaveAttribute('aria-expanded', 'true')
      const id = await panel.getAttribute('id')
      expect(id).toBeTruthy()
      await expect(button).toHaveAttribute('aria-controls', id!)
      // the intro of the tool comes into it
      await expect(panel.getByTestId('tool-about-lead')).toBeVisible({ timeout: 20_000 })

      const [b, p, header] = await Promise.all([
        button.boundingBox(),
        panel.boundingBox(),
        page.locator('.page-header').boundingBox(),
      ])
      // the full width of the header, which is the frame's: from the title's edge to the end of the row
      expect(Math.abs(p!.x - header!.x), 'left edge').toBeLessThanOrEqual(TOLERANCE)
      expect(Math.abs((p!.x + p!.width) - (header!.x + header!.width)), 'right edge').toBeLessThanOrEqual(TOLERANCE)
      expect(p!.width).toBeGreaterThan(Math.min(width, 1344) - 200)
      // under the button
      expect(p!.y).toBeGreaterThanOrEqual(b!.y + b!.height)
      // and it closes with the button
      await button.click()
      await expect(panel).toBeHidden()
      await expect(button).toHaveAttribute('aria-expanded', 'false')
    })
  }

  test(`${path} at 390px: the About panel is the full width of the window under the title, and Escape closes it`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    const { button, panel } = await open(page, baseURL!, path)
    // the ⓘ names a panel that is always there, hidden
    await expect(button).toHaveAttribute('aria-expanded', 'false')
    await expect(panel).toBeHidden()
    await button.click()
    await expect(panel).toBeVisible()
    const [p, title] = await Promise.all([panel.boundingBox(), page.locator('.page-title').boundingBox()])
    // edge to edge (GH-4227)
    expect(Math.abs(p!.x), 'left edge').toBeLessThanOrEqual(TOLERANCE)
    expect(Math.abs(p!.width - 390), 'width').toBeLessThanOrEqual(TOLERANCE)
    expect(p!.y).toBeGreaterThan(title!.y + title!.height)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1)).toBe(true)
    await expect(button).toHaveAttribute('aria-controls', (await panel.getAttribute('id'))!)

    await page.keyboard.press('Escape')
    await expect(panel).toBeHidden()
    await expect(button).toHaveAttribute('aria-expanded', 'false')
    await expect(button).toBeFocused()
  })
}

test('the button is a button of the keyboard: Enter and Space open and close the panel, and the way on is into the panel', async ({ page, baseURL }) => {
  await page.setViewportSize({ width: 1280, height: 900 })
  const { button, panel } = await open(page, baseURL!, '/explorer')
  await button.focus()
  await page.keyboard.press('Enter')
  await expect(panel).toBeVisible()
  await expect(button).toBeFocused()
  await expect(panel.getByTestId('tool-about-lead')).toBeVisible({ timeout: 20_000 })
  await page.keyboard.press('Space')
  await expect(panel).toBeHidden()
  await page.keyboard.press('Space')
  await expect(panel).toBeVisible()
  await expect(panel.getByTestId('tool-about-faq')).toBeVisible({ timeout: 20_000 })

  // a question is a disclosure of its own, closed, which the keyboard opens
  const question = panel.locator('details > summary').first()
  await question.focus()
  await expect(question.locator('xpath=..')).not.toHaveAttribute('open', /.*/)
  await page.keyboard.press('Enter')
  await expect(question.locator('xpath=..')).toHaveAttribute('open', /.*/)
  // and the link to the documentation is reached by Tab, in the page's own order: from the last question, which is closed, the next stop is the link
  await expect(panel.getByTestId('tool-about-docs')).toHaveAttribute('href', '/docs/web-app/explorer')
  await panel.locator('details > summary').last().focus()
  await page.keyboard.press('Tab')
  await expect(panel.getByTestId('tool-about-docs')).toBeFocused()
})
