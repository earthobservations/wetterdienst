import type { Page } from '@playwright/test'

/** What the live region of an announcer that was drawn after the recording began held, and the language its root had, when the document changed */
export interface AnnouncerChange { text: string, lang: string | null }

/**
 * Records every text and `lang` that a route announcer which is not on the page yet holds, from the moment of the call (GH-4742). A screen reader that reads a live region
 * at its insertion reads what it holds then, in the language it has then, so the record is made at every change of the document, not of the region alone: the region is
 * not there yet when the error page replaces `app.vue`, which is what is looked at. The announcer that is on the page when the recording begins is the page that is left,
 * and says its own title; it is not recorded. Each announcer is recorded when it is inserted, with its first text, and at each change after it, as the document has it when
 * the browser reports the mutations (a script's own steps between two reports are not seen, and a region inserted and given its text in one step is one record).
 *
 * @param page The page that is open, before the error is shown
 */
export async function recordNewAnnouncers(page: Page): Promise<void> {
  await page.evaluate(() => {
    const before = new Set(document.querySelectorAll('.nuxt-route-announcer'))
    const seen: AnnouncerChange[] = []
    const window_ = window as unknown as { newAnnouncers: AnnouncerChange[], stopAnnouncers?: () => void }
    window_.stopAnnouncers?.()
    window_.newAnnouncers = seen
    // the last state of each announcer: two that alternate are not one that repeats
    const last = new Map<Element, string>()
    const note = () => {
      for (const root of document.querySelectorAll('.nuxt-route-announcer')) {
        if (before.has(root))
          continue
        const change = { text: root.querySelector('[aria-live]')?.textContent ?? '', lang: root.getAttribute('lang') }
        const key = JSON.stringify(change)
        // the same state twice is one change (a mutation of something else of the document)
        if (last.get(root) !== key) {
          last.set(root, key)
          seen.push(change)
        }
      }
    }
    const observer = new MutationObserver(note)
    observer.observe(document, { childList: true, characterData: true, attributes: true, subtree: true })
    // what the browser has queued and not yet reported is read before the end, so that the last change is in the record
    window_.stopAnnouncers = () => {
      observer.takeRecords()
      note()
      observer.disconnect()
    }
  })
}

/**
 * What the announcers drawn since `recordNewAnnouncers` held, in order; the recording ends
 *
 * @param page The page that is open
 */
export function newAnnouncements(page: Page): Promise<AnnouncerChange[]> {
  return page.evaluate(() => {
    const window_ = window as unknown as { newAnnouncers: AnnouncerChange[], stopAnnouncers?: () => void }
    window_.stopAnnouncers?.()
    // a navigation that is a load of the page (a path the router does not know in production) takes the recording with it
    if (!window_.newAnnouncers)
      throw new Error('the recording is gone: the page was loaded again after it began')
    return window_.newAnnouncers
  })
}
