// The steps of a guided tour (GH-5035) and where the reader is in them. A tool describes its steps; what they look
// like is `components/GuidedTour.vue`. Nothing here knows of a tool.

export interface TourStep {
  /** The elements the step marks, as one area (a CSS selector, `[data-tour="..."]`) */
  target: string
  title: () => string
  text: () => string
  /** The label of the button that goes on, where it is not "Next" */
  nextLabel?: () => string
  /** The reader may touch the marked area (a table to swipe); else it is shown and not operated */
  interactive?: boolean
  /** Done as the reader goes on from the step by its button */
  action?: () => void
  /** Brings the page to what the step shows. Called whenever what it reads changes, so it does nothing where there is nothing to do */
  prepare?: () => void
  /** Whether what the step shows is there; a step without it is always ready */
  ready?: () => boolean
  /** What went wrong, in the words of the page, or null */
  failure?: () => string | null
}

/** A step still not ready after this long is said to take longer than usual, with a Retry */
export const TOUR_SLOW_MS = 15_000

export type TourState = 'ready' | 'working' | 'slow' | 'failed'

export function useGuidedTour(steps: () => readonly TourStep[], end: () => void) {
  const index = ref(0)
  const count = computed(() => steps().length)
  const step = computed(() => steps()[index.value]!)
  const failure = computed(() => step.value.failure?.() ?? null)
  const ready = computed(() => step.value.ready?.() ?? true)

  const slow = ref(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  /** Starts the wait anew: another step, or a Retry */
  function waitAnew() {
    slow.value = false
    clearTimeout(timer)
    timer = ready.value ? undefined : setTimeout(() => (slow.value = true), TOUR_SLOW_MS)
  }
  watch([index, ready, failure], waitAnew, { immediate: true })
  onScopeDispose(() => clearTimeout(timer))

  watchEffect(() => step.value.prepare?.(), { flush: 'post' })

  const state = computed((): TourState => {
    if (failure.value)
      return 'failed'
    if (ready.value)
      return 'ready'
    return slow.value ? 'slow' : 'working'
  })

  function next() {
    // a step whose content is not there is not left for the one that builds on it
    if (state.value !== 'ready')
      return
    step.value.action?.()
    if (index.value === count.value - 1)
      end()
    else
      index.value++
  }
  function back() {
    if (index.value > 0)
      index.value--
  }

  return { index, count, step, state, failure, next, back, waitAnew }
}
