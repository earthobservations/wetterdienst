import { PHONE_QUERY } from '~/composables/usePhone'
import { GHCN_LIST_TIMEOUT_MS } from '~/utils/within-deadline'

/** What a tool marks its result with: the heading, or what stands for it while it loads or has failed. It takes the focus */
const RESULT = '[data-example-result]'
/** What is to be seen whole where it is not the result's own mark: the Explorer's chart, below its heading and what is folded away there */
const VIEW = '[data-example-view]'
/** How long a result is waited for: longer than the slowest read a tool waits for itself */
const PATIENCE_MS = GHCN_LIST_TIMEOUT_MS + 60_000
/** What says the reader has taken over the scrolling */
const READER_MOVES = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const

/**
 * Whether an element is where the reader sees it, and the page is therefore left as it is: the one rule of when a pressed example moves the page (GH-4789).
 *
 * A phone's window is short and the result stands below the choice, so there it is in place only at the top, under the header. A wider window is left
 * where the top of the element is below what the page keeps clear for the header, with at least a third of the room left under it: less is a sliver. A
 * view, which is read as a whole, needs its whole height there, as far as the window has it.
 */
function inPlace(element: Element, phone: boolean) {
  const page = getComputedStyle(document.documentElement)
  const from = (Number.parseFloat(page.scrollPaddingTop) || 0) + (Number.parseFloat(getComputedStyle(element).scrollMarginTop) || 0)
  const to = window.innerHeight - (Number.parseFloat(page.scrollPaddingBottom) || 0)
  const { top, height } = element.getBoundingClientRect()
  // two pixels for what `scrollIntoView` rounds away
  if (phone)
    return Math.abs(top - from) < 2
  const sliver = (to - from) / 3
  const needed = element.matches(VIEW) ? Math.max(sliver, Math.min(height, to - from)) : sliver
  return top >= from - 2 && to - top >= needed - 2
}

/** Ends the arrival under way, of whichever tool: one at a time, as a row of examples is gone with its tool */
let stop: (() => void) | undefined

/**
 * Takes the reader to the result of a pressed example (GH-4789). The link is gone with the choice it made, so the focus goes to the page and then to the
 * result; where the result is not in place (`inPlace`), the page scrolls to it as well. The page stops moving as soon as the reader does anything
 * themselves, and once the result has been in place; the focus is handed on for as long as it is where this put it.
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
    // what has been in place: it is not brought there again, as the reader may have left it in a way that says nothing but `scroll`
    let arrived: Element | null = null
    // what a scroll of ours is on its way to: it is in place only at the top, as a smooth scroll passes the wider rule before it has ended
    let aimed: Element | null = null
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
      const target = main.querySelector(VIEW) ?? result
      if (moved || arrived === target || document.activeElement !== result)
        return
      if (inPlace(target, phone || aimed === target)) {
        arrived = target
        return
      }
      // again as the page grows: while loading it is too short to bring the heading to the top
      const now = `${Math.round(target.getBoundingClientRect().top + window.scrollY)}/${document.documentElement.scrollHeight}`
      if (now !== scrolled) {
        scrolled = now
        aimed = target
        target.scrollIntoView({ block: 'start', behavior })
      }
    }

    const reached = () => {
      const target = main.querySelector(VIEW) ?? main.querySelector(RESULT)
      if (target && inPlace(target, true))
        arrived = target
    }

    const observer = new MutationObserver(follow)
    observer.observe(main, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-example-result', 'data-example-view'] })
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
