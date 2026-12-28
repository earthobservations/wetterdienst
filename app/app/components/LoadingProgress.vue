<script setup lang="ts">
// What a long load shows (GH-5211): what is loading at once, and, only where it takes a while, how long it has
// taken so far and a button that gives it up. No percentage: no request says how far it is.
// Mounted whether or not anything loads, so that its live region is there before there is anything to announce.
const props = defineProps<{
  active: boolean
  /** What is loading, as a sentence */
  label: string
  /** The load in hand, where one can take another's place while still active: the time starts again with it */
  run?: unknown
}>()

const emit = defineEmits<{
  cancel: []
  /** Cancel had the focus and went by itself, as the load ended or another took its place: the parent places the focus */
  focusLost: []
}>()

/** A quick answer shows the label alone: the time and the button would only flash */
const SLOW_AFTER_SECONDS = 3
/** How long the live region keeps that a load was cancelled: said by then, and not to be found there later */
const CANCELLED_SAID_MS = 5000
/** The live region says the time once it is slow, and then only this often */
const ANNOUNCE_EVERY_SECONDS = 30

const { t } = useI18n()
const formatLanguage = useFormatLanguage()

const seconds = ref(0)
const slow = computed(() => props.active && seconds.value >= SLOW_AFTER_SECONDS)
const announcement = ref('')
const labelId = useId()

function duration(total: number): string {
  const unit = (value: number, name: 'minute' | 'second') => new Intl.NumberFormat(formatLanguage.value, { style: 'unit', unit: name, unitDisplay: 'long' }).format(value)
  return total < 60 ? unit(total, 'second') : `${unit(Math.floor(total / 60), 'minute')} ${unit(total % 60, 'second')}`
}
const elapsed = computed(() => t('loadingProgress.elapsed', { time: duration(seconds.value) }))

let timer: ReturnType<typeof setInterval> | undefined
function stop() {
  clearInterval(timer)
  timer = undefined
}
// not on the server, where nothing loads for long and a timer would outlive the page
onMounted(() => {
  watch([() => props.active, () => props.run], ([active]) => {
    stop()
    seconds.value = 0
    if (!active)
      return
    announcement.value = ''
    const started = Date.now()
    let due = SLOW_AFTER_SECONDS
    timer = setInterval(() => {
      // from the clock, not from the ticks: a tab in the background has its timers slowed
      seconds.value = Math.floor((Date.now() - started) / 1000)
      if (seconds.value < due)
        return
      due = seconds.value - seconds.value % ANNOUNCE_EVERY_SECONDS + ANNOUNCE_EVERY_SECONDS
      announcement.value = `${props.label} ${elapsed.value}`
    }, 1000)
  }, { immediate: true })
})
onScopeDispose(stop)
const box = ref<HTMLElement | null>(null)
let cancelled = false
let forget: ReturnType<typeof setTimeout> | undefined
onScopeDispose(() => clearTimeout(forget))

watch(() => props.active, (active) => {
  if (active)
    cancelled = false
  // a load given up is said instead of its time
  else if (!cancelled)
    announcement.value = ''
})
// before the page is patched, so the button and its focus are still there
watch(slow, (shown) => {
  if (!shown && !cancelled && box.value?.contains(document.activeElement))
    void nextTick(() => emit('focusLost'))
})

function cancel() {
  cancelled = true
  announcement.value = t('loadingProgress.cancelled')
  clearTimeout(forget)
  forget = setTimeout(() => {
    if (announcement.value === t('loadingProgress.cancelled'))
      announcement.value = ''
  }, CANCELLED_SAID_MS)
  emit('cancel')
}
</script>

<template>
  <div class="contents">
    <div v-if="active" ref="box" class="flex items-start gap-2 text-sm text-muted" data-testid="loading-progress">
      <span
        role="progressbar" :aria-labelledby="labelId" :aria-valuetext="slow ? elapsed : undefined"
        class="mt-0.5 flex shrink-0"
      >
        <UIcon name="i-ph-circle-notch" class="size-4 motion-safe:animate-spin" aria-hidden="true" />
      </span>
      <div class="min-w-0 space-y-1">
        <p :id="labelId">
          {{ label }}
        </p>
        <template v-if="slow">
          <p data-testid="loading-elapsed">
            {{ elapsed }}
          </p>
          <UButton :label="t('loadingProgress.cancel')" icon="i-ph-x" size="xs" color="neutral" variant="outline" data-testid="loading-cancel" @click="cancel" />
        </template>
      </div>
    </div>
    <p role="status" class="sr-only" data-testid="loading-live">
      {{ announcement }}
    </p>
  </div>
</template>
