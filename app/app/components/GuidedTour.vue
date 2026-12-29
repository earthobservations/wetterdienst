<script setup lang="ts">
import type { TourStep } from '~/composables/useGuidedTour'
import type { TourBox, TourPlacement } from '~/utils/tour-placement'
import { overlayIsOpen } from '~/composables/useBarsHideOnScroll'
import { useGuidedTour } from '~/composables/useGuidedTour'
import { placeTour, roomBottom, scrollDistance, unionBox } from '~/utils/tour-placement'

// The look of a guided tour (GH-5035): the page dimmed but for what a step marks, and a hint beside it, on a phone a
// sheet at the bottom. It is a dialog and not a modal one: the marked area stays readable to a screen reader and the
// keyboard, and no focus is trapped; the dimmed part takes no clicks. The focus goes to the hint at each step, which
// announces its title and text once. Escape and the X end it.
const props = defineProps<{ steps: readonly TourStep[] }>()
const emit = defineEmits<{
  end: []
  /** The reader asks again for what a step is waiting for */
  retry: [step: number]
}>()

const { t } = useI18n()
const phone = usePhone()
const { index, count, step, state, failure, next, back, waitAnew } = useGuidedTour(() => props.steps, () => emit('end'))

const titleId = useId()
const textId = useId()
const hint = ref<HTMLElement | null>(null)
const placement = shallowRef<TourPlacement>({ hole: null, hint: null })

const HEADER_ROOM = 88
const PHONE_HEADER_ROOM = 16

function targetBox(): TourBox | null {
  const elements = Array.from(document.querySelectorAll<HTMLElement>(step.value.target))
  return unionBox(elements.map(element => element.getBoundingClientRect()).filter(box => box.width > 0 && box.height > 0))
}

// the window as far as the tab bar of a narrow layout, which the hint does not stand on
function windowHeight() {
  const bar = document.querySelector('.app-tabbar')?.getBoundingClientRect()
  return bar && bar.height > 0 && bar.top > window.innerHeight / 2 ? Math.min(bar.top, window.innerHeight) : window.innerHeight
}

// A smooth scroll of the tour's under way: where it ends, and where the target stands then, else null. The hint beside
// the target is put there at once: following the target on the way, it carried "Next" from under the pointer, and a
// click was lost
let arrival: { at: number, box: TourBox } | null = null
let lastY = 0
let stillFrames = 0
function destination() {
  if (arrival) {
    stillFrames = window.scrollY === lastY ? stillFrames + 1 : 0
    lastY = window.scrollY
    // there, or stopped short of it
    if (Math.abs(arrival.at - window.scrollY) < 1 || stillFrames > 10)
      arrival = null
  }
  return arrival?.box ?? null
}
// A scroll of the reader's own takes over from the tour's. A press of a button is none: it is what the hint stands still for
const SCROLL_KEYS = ['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End']
function takeOver(event: Event) {
  if (event.type === 'keydown') {
    const { key } = event as KeyboardEvent
    // the space bar presses a button of the hint, and scrolls the page from anywhere else
    if (SCROLL_KEYS.includes(key) || (key === ' ' && !(event.target as Element).closest?.('button')))
      arrival = null
  }
  // a press of the mouse stops no scroll of the tour's, but for one on the scroll bar; a touch off the hint does
  else if (event.type === 'wheel'
    || (event.type === 'touchstart' ? !hint.value?.contains(event.target as Node) : event.target === document.documentElement)) {
    arrival = null
  }
}
for (const type of ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const)
  useEventListener(window, type, takeOver, { capture: true, passive: true })

const reducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

/** Scrolls the page by `distance`, smoothly unless the reader asks for less motion */
function scrollPage(distance: number) {
  arrival = null
  if (reducedMotion()) {
    window.scrollBy({ top: distance, behavior: 'auto' })
    return
  }
  // there and back before anything is painted, for where the target will stand: a sticky one does not go with the page
  const from = window.scrollY
  window.scrollTo({ top: from + distance, behavior: 'instant' })
  const at = window.scrollY
  const box = targetBox()
  window.scrollTo({ top: from, behavior: 'instant' })
  if (box && at !== from)
    arrival = { at, box }
  lastY = from
  stillFrames = 0
  window.scrollBy({ top: distance, behavior: 'smooth' })
}

function place() {
  const view = { width: document.documentElement.clientWidth || window.innerWidth, height: windowHeight() }
  const box = hint.value?.getBoundingClientRect()
  const size = { width: box?.width ?? 0, height: box?.height ?? 0 }
  const sheetTop = phone.value ? box?.top ?? view.height : null
  const found = placeTour(targetBox(), size, view, sheetTop)
  const ahead = destination()
  if (ahead)
    found.hint = placeTour(ahead, size, view, sheetTop).hint
  // written only where it moved, as this runs on every frame
  if (JSON.stringify(found) !== JSON.stringify(placement.value))
    placement.value = found
}

// The page is scrolled to what a step marks once, when it is there: a reader who scrolls afterwards is left to it. It is
// scrolled again where the target moved away for a reason of the tour's: a window of another width, a step that loads anew
let scrolledTo = -1
let width = 0
useEventListener('resize', () => {
  // the height alone changes with a phone's address bar, which moves nothing
  if (window.innerWidth !== width)
    scrolledTo = -1
  width = window.innerWidth
})
watch(state, (now) => {
  if (now !== 'ready')
    scrolledTo = -1
})
function bringIntoView() {
  const target = targetBox()
  if (!target || scrolledTo === index.value)
    return
  scrolledTo = index.value
  const own = hint.value?.getBoundingClientRect()
  const bottom = phone.value
    ? (own?.top ?? windowHeight()) - 16
    : roomBottom(target, own ?? { width: 0, height: 0 }, { width: window.innerWidth, height: windowHeight() }) - 16
  // a window too low for fixed bars scrolls its header away with the page (main.css), which leaves its room free
  const low = window.matchMedia?.('(max-height: 30rem)').matches
  let distance = scrollDistance(target, phone.value || low ? PHONE_HEADER_ROOM : HEADER_ROOM, bottom)
  // a phone's header is away while the page is scrolled down, and comes back as it is scrolled up
  if (phone.value && distance < 0)
    distance = scrollDistance(target, HEADER_ROOM, bottom)
  scrollPage(distance)
}

// The page moves under the tour (a list that loads, the bars of a phone, a window resized), so the hole follows it on
// every frame for as long as the tour is open
let frame = 0
// a dialog that is opened during the tour (the search, "Get this data") is over the page: the tour stands aside until it
// is closed, rather than lie over it
const covered = ref(false)
function follow() {
  covered.value = !!document.querySelector('[role="dialog"][data-state="open"]')
  // only once what the step shows is in: a card that is still empty is not where it will be
  if (state.value === 'ready' || state.value === 'failed')
    bringIntoView()
  place()
  frame = requestAnimationFrame(follow)
}

async function focusHint() {
  await nextTick()
  hint.value?.focus({ preventScroll: true })
}
watch(index, () => {
  scrolledTo = -1
  void focusHint()
})

function onKeydown(event: KeyboardEvent) {
  // a list, menu or dialog that is open is closed by this key, and not the tour: they listen on the window, after this
  // and what closes on it by itself says so (the chart's readout)
  if (event.key !== 'Escape' || event.defaultPrevented || overlayIsOpen(document) || document.querySelector('[data-closes-on-escape]'))
    return
  event.preventDefault()
  emit('end')
}
useEventListener(document, 'keydown', onKeydown)

onMounted(() => {
  width = window.innerWidth
  follow()
  void focusHint()
})
onBeforeUnmount(() => cancelAnimationFrame(frame))

function retry() {
  emit('retry', index.value)
  waitAnew()
  // the button goes with the failure: the focus stays with the hint
  void focusHint()
}

const px = (value: number) => `${value}px`
// the four parts of the dimming, around the hole
const shades = computed(() => {
  const hole = placement.value.hole
  if (!hole)
    return [{ inset: '0' }]
  const bottom = hole.top + hole.height
  return [
    { left: '0', right: '0', top: '0', height: px(hole.top) },
    { left: '0', right: '0', top: px(bottom), bottom: '0' },
    { left: '0', width: px(hole.left), top: px(hole.top), height: px(hole.height) },
    { left: px(hole.left + hole.width), right: '0', top: px(hole.top), height: px(hole.height) },
  ]
})
const holeStyle = computed(() => {
  const hole = placement.value.hole
  return hole ? { left: px(hole.left), top: px(hole.top), width: px(hole.width), height: px(hole.height) } : null
})
const hintStyle = computed(() => placement.value.hint && !phone.value
  ? { left: px(placement.value.hint.left), top: px(placement.value.hint.top) }
  : undefined)
const last = computed(() => index.value === count.value - 1)
</script>

<template>
  <Teleport to="body">
    <div v-show="!covered" class="guided-tour" data-print="hide">
      <div v-for="(shade, at) in shades" :key="at" class="tour-shade" :style="shade" aria-hidden="true" />
      <!-- the ring around the marked area; it takes the clicks where the area is not to be operated -->
      <div v-if="holeStyle" class="tour-ring" :class="{ 'pointer-events-none': step.interactive }" :style="holeStyle" data-testid="tour-ring" aria-hidden="true" />
      <div
        ref="hint"
        class="tour-hint"
        :class="{ 'tour-sheet': phone }"
        :style="hintStyle"
        role="dialog"
        tabindex="-1"
        :aria-labelledby="titleId"
        :aria-describedby="textId"
        data-testid="tour-hint"
      >
        <p class="text-sm text-muted">
          {{ t('tour.progress', { n: index + 1, total: count }) }}
        </p>
        <h2 :id="titleId" class="pr-10 text-lg font-bold leading-tight">
          {{ step.title() }}
        </h2>
        <p :id="textId" class="mt-1">
          {{ step.text() }}
        </p>
        <UButton
          icon="i-ph-x"
          color="neutral"
          variant="ghost"
          class="tour-close"
          :aria-label="t('tour.end')"
          :title="t('tour.end')"
          data-testid="tour-end"
          @click="emit('end')"
        />
        <!-- in the page from the start, so that what comes into it is announced -->
        <div role="status" class="text-sm">
          <p v-if="state === 'working'" class="mt-2 flex items-center gap-2 text-muted">
            <UIcon name="i-ph-circle-notch" class="shrink-0 animate-spin motion-reduce:animate-none" />
            {{ t('common.loading') }}
          </p>
          <p v-else-if="state === 'slow'" class="mt-2">
            {{ t('tour.slow') }}
          </p>
          <p v-else-if="state === 'failed'" class="mt-2 flex items-start gap-2 text-error" data-testid="tour-failure">
            <UIcon name="i-ph-warning-circle" class="mt-0.5 shrink-0" />
            <span>{{ failure }}</span>
          </p>
        </div>
        <RetryButton v-if="state === 'slow' || state === 'failed'" class="mt-2" data-testid="tour-retry" @retry="retry" />
        <div class="mt-4 flex items-center gap-2">
          <UButton v-if="index > 0" :label="t('tour.back')" color="neutral" variant="subtle" class="tour-button" data-testid="tour-back" @click="back" />
          <!-- `aria-disabled` and not `disabled`, which would take the focus away -->
          <UButton
            :label="step.nextLabel?.() ?? (last ? t('tour.done') : t('tour.next'))"
            class="tour-button ml-auto"
            :class="state === 'ready' ? '' : 'opacity-60'"
            :aria-disabled="state === 'ready' ? undefined : 'true'"
            data-testid="tour-next"
            @click="next"
          />
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style>
/* a list or menu opened in the marked area is over the dimming */
body:has(.guided-tour) [data-reka-popper-content-wrapper] {
  z-index: 70 !important;
}
/* a phone's toasts stand at the top while the sheet is at the bottom, not over its buttons */
@media (width < 40rem) {
  body:has(.guided-tour .tour-sheet) .app-toast-viewport {
    top: calc(var(--safe-top, 0px) + 0.5rem);
    bottom: auto;
  }
}
/* over the header and the tab bar */
.tour-shade,
.tour-ring,
.tour-hint {
  position: fixed;
  z-index: 60;
}
.tour-shade {
  background: rgb(11 26 51 / 0.55);
}
.tour-ring {
  border-radius: 12px;
  outline: 3px solid var(--ui-primary);
}
.tour-hint {
  width: min(22rem, calc(100vw - 1rem));
  max-height: calc(100dvh - 1rem);
  overflow-y: auto;
  border: 1px solid var(--ui-border);
  border-radius: 14px;
  background: var(--ui-bg);
  color: var(--ui-text);
  padding: 1.125rem 1.25rem 1rem;
  box-shadow: 0 18px 50px -12px rgb(11 26 51 / 0.55);
}
/* a phone's: a sheet at the foot of the window, over the tab bar (dimmed, and takes no clicks) and clear of the safe
   area. It does not follow the tab bar as that hides on scroll: its buttons would move from under the finger */
.tour-hint.tour-sheet {
  left: 0;
  right: 0;
  bottom: 0;
  padding-bottom: calc(1rem + var(--safe-bottom));
  width: auto;
  max-height: 60dvh;
  padding-left: calc(1.25rem + var(--safe-left));
  padding-right: calc(1.25rem + var(--safe-right));
  border-radius: 18px 18px 0 0;
}
.tour-close {
  position: absolute;
  top: 0.5rem;
  right: 0.5rem;
  min-width: 2.75rem;
  min-height: 2.75rem;
  justify-content: center;
}
.tour-button {
  min-height: 2.75rem;
  padding-inline: 1rem;
}
</style>
