<script setup lang="ts">
// What a long load shows (GH-5211): what is loading at once, and, only where it takes a while, how long it has
// taken so far and a button that gives it up. A bar only where the load says how many of its stations are read
// (GH-5219); otherwise nothing says how far it is, and nothing is made up.
// Mounted whether or not anything loads, so that its live region is there before there is anything to announce.
const props = defineProps<{
  active: boolean
  /** What is loading, as a sentence */
  label: string
  /** The load in hand, where one can take another's place while still active: the time starts again with it */
  run?: unknown
  /** How many of its stations have been read, where the load says so */
  count?: { done: number, total: number } | null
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
// the bar comes with the time, as neither is worth a flash
const bar = computed(() => slow.value && props.count && props.count.total > 1 ? props.count : null)
const counted = computed(() => bar.value ? t('loadingProgress.counted', { done: bar.value.done, count: bar.value.total }, bar.value.total) : '')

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
      announcement.value = [props.label, counted.value, elapsed.value].filter(Boolean).join(' ')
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
        :role="bar ? undefined : 'progressbar'" :aria-labelledby="bar ? undefined : labelId"
        :aria-valuetext="slow && !bar ? elapsed : undefined" class="mt-0.5 flex shrink-0"
      >
        <UIcon name="i-ph-circle-notch" class="size-4 motion-safe:animate-spin" aria-hidden="true" />
      </span>
      <div class="min-w-0 space-y-1">
        <p :id="labelId">
          {{ label }}
        </p>
        <div v-if="bar" class="space-y-1">
          <div
            role="progressbar" :aria-labelledby="labelId" aria-valuemin="0" :aria-valuemax="bar.total"
            :aria-valuenow="bar.done" :aria-valuetext="counted" class="h-2 w-60 max-w-full overflow-hidden rounded-full bg-accented"
          >
            <div class="h-full rounded-full bg-primary motion-safe:transition-[width]" :style="{ width: `${100 * bar.done / bar.total}%` }" />
          </div>
          <p data-testid="loading-counted">
            {{ counted }}
          </p>
        </div>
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
