import { PHONE_QUERY } from '~/composables/usePhone'

/** What a tool marks its result with: the heading, or what stands for it while it loads or has failed */
const RESULT = '[data-example-result]'
/** How long a result is waited for: a forecast or a long record takes a few seconds */
const PATIENCE_MS = 30_000
/** What says the reader has taken over, and the page is left to them */
const READER_MOVES = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const

/**
 * Takes the reader to the result of a pressed example (GH-4789). The link is gone with the choice it made, so the focus goes to the page and then to the
 * result; on a phone, where the result is below the choice, the page scrolls to it as well. Both stop as soon as the reader does anything themselves.
 */
export function useExampleArrival() {
  const route = useRoute()
  const router = useRouter()
  let stop: (() => void) | undefined

  return () => {
    const main = document.getElementById('content')
    if (!main)
      return
    stop?.()
    const page = route.path
    const phone = window.matchMedia(PHONE_QUERY).matches
    const behavior: ScrollBehavior = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
    let focused: HTMLElement = main
    let scrolled = ''
    main.focus({ preventScroll: true })

    const follow = () => {
      const result = main.querySelector<HTMLElement>(RESULT)
      if (!result)
        return
      // a loading state that the result has taken the place of leaves the focus on the body
      const lost = !focused.isConnected && document.activeElement === document.body
      if (result !== focused && (lost || document.activeElement === focused)) {
        if (!result.hasAttribute('tabindex'))
          result.setAttribute('tabindex', '-1')
        result.focus({ preventScroll: true })
        focused = result
      }
      if (!phone)
        return
      // again as the page grows: while loading it is too short to bring the heading to the top
      const now = `${Math.round(result.getBoundingClientRect().top + window.scrollY)}/${document.documentElement.scrollHeight}`
      if (now !== scrolled) {
        scrolled = now
        result.scrollIntoView({ block: 'start', behavior })
      }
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
    const timer = setTimeout(end, PATIENCE_MS)
    undo.push(() => clearTimeout(timer), router.afterEach((to) => {
      if (to.path !== page)
        end()
    }))
    for (const type of READER_MOVES) {
      window.addEventListener(type, end, true)
      undo.push(() => window.removeEventListener(type, end, true))
    }
    stop = end
  }
}
