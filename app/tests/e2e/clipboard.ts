import type { Page } from '@playwright/test'

/**
 * Stands in for the clipboard of the page and keeps what was written to it, which a test reads back with `copiedText`. The browsers differ in what a test may ask of the
 * real one (Chrome has the permissions `clipboard-read` and `clipboard-write`, Firefox has neither), and a stub tests what the app does, which is to write the text.
 * Call it before the page is opened.
 *
 * @param page The page of the test
 */
export async function stubClipboard(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const copied: string[] = []
    const stub = {
      writeText: async (text: string) => {
        copied.push(String(text))
      },
      readText: async () => copied.at(-1) ?? '',
    };
    (window as unknown as { __copied: string[] }).__copied = copied
    Object.defineProperty(navigator, 'clipboard', { configurable: true, get: () => stub })
  })
}

/** The last text the page wrote to its clipboard, or an empty text where it wrote none */
export function copiedText(page: Page): Promise<string> {
  return page.evaluate(() => (window as unknown as { __copied: string[] }).__copied.at(-1) ?? '')
}
