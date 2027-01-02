import { PHONE_QUERY } from '~/composables/usePhone'
import { GHCN_LIST_TIMEOUT_MS } from '~/utils/within-deadline'

/** What a tool marks its result with: the heading, or what stands for it while it loads or has failed */
const RESULT = '[data-example-result]'
/** How long a result is waited for: longer than the slowest read a tool waits for itself */
const PATIENCE_MS = GHCN_LIST_TIMEOUT_MS + 60_000
/** What says the reader has taken over the scrolling */
const READER_MOVES = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const

/** Whether an element is where `scrollIntoView` at its start puts it, under what the page keeps clear for the header */
function atTop(element: Element) {
  const margin = Number.parseFloat(getComputedStyle(element).scrollMarginTop) || 0
  const padding = Number.parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0
  return Math.abs(element.getBoundingClientRect().top - margin - padding) < 2
}

/** Ends the arrival under way, of whichever tool: one at a time, as a row of examples is gone with its tool */
let stop: (() => void) | undefined

/**
 * Takes the reader to the result of a pressed example (GH-4789). The link is gone with the choice it made, so the focus goes to the page and then to the
 * result; on a phone, where the result is below the choice, the page scrolls to it as well. The page stops moving as soon as the reader does anything
 * themselves; the focus is handed on for as long as it is where this put it.
 */
export function useExampleArrival() {
  const route = useRoute()
  const router = useRouter()

  return () => {
    const main = document.getElementById('content')
    if (!main)
      return
    stop?.()
    // an address with a slash at its end is the same page as the example's link without it
    const trimmed = (path: string) => path.replace(/(?<=.)\/+$/, '')
    const page = trimmed(route.path)
    const phone = window.matchMedia(PHONE_QUERY).matches
    const behavior: ScrollBehavior = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
    let focused: HTMLElement = main
    let scrolled = ''
    // what has been brought to the top: it is not brought there again, as the reader may have left it in a way that says nothing but `scroll`
    let arrived: Element | null = null
    let moved = false
    const takenOver = () => {
      moved = true
    }
    main.focus({ preventScroll: true })

    const follow = () => {
      const result = main.querySelector<HTMLElement>(RESULT)
      // a loading state that something has taken the place of leaves the focus on the body
      const lost = !focused.isConnected && document.activeElement === document.body
      if (!result) {
        // an answer with nothing to mark, as an empty one: the page has the focus, not the body
        if (lost) {
          main.focus({ preventScroll: true })
          focused = main
        }
        return
      }
      const ours = lost || document.activeElement === focused
      if (result !== focused && ours) {
        if (!result.hasAttribute('tabindex'))
          result.setAttribute('tabindex', '-1')
        result.focus({ preventScroll: true })
        focused = result
      }
      // a reader who has moved the focus elsewhere, by a screen reader too, is not pulled back
      if (!phone || moved || arrived === result || document.activeElement !== result)
        return
      // again as the page grows: while loading it is too short to bring the heading to the top
      const now = `${Math.round(result.getBoundingClientRect().top + window.scrollY)}/${document.documentElement.scrollHeight}`
      if (now !== scrolled) {
        scrolled = now
        result.scrollIntoView({ block: 'start', behavior })
      }
    }

    const reached = () => {
      const result = main.querySelector(RESULT)
      if (result && atTop(result))
        arrived = result
    }

    const observer = new MutationObserver(follow)
    observer.observe(main, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-example-result'] })
    // what undoes each thing that watches, run once by whichever ends it first
    const undo: (() => void)[] = [() => observer.disconnect()]
    const end = () => {
      for (const one of undo.splice(0))
        one()
      stop = undefined
    }
    // the reader has gone elsewhere where what was focused is still there without the focus; asked a moment later, once a removal or our own move is done
    const left = (event: FocusEvent) => {
      const from = event.target
      setTimeout(() => {
        if (from === focused && focused.isConnected && document.activeElement !== focused)
          end()
      })
    }
    const timer = setTimeout(end, PATIENCE_MS)
    undo.push(() => clearTimeout(timer), router.afterEach((to) => {
      if (trimmed(to.path) !== page)
        end()
    }))
    for (const type of READER_MOVES) {
      window.addEventListener(type, takenOver, true)
      undo.push(() => window.removeEventListener(type, takenOver, true))
    }
    main.addEventListener('focusout', left)
    window.addEventListener('scroll', reached, { passive: true })
    // a step back or forward is the reader's own way to another page of the tool: nothing was pressed there
    window.addEventListener('popstate', end)
    undo.push(() => main.removeEventListener('focusout', left), () => window.removeEventListener('scroll', reached), () => window.removeEventListener('popstate', end))
    stop = end
  }
}
