<script setup lang="ts">
// "Show me how" (GH-5035), where a tool has it: in the empty area of the tool on a wide window, and in the page header on
// a phone, or once there is no empty area, there as a link.
//
// A page whose header must not grow on a phone (`still`, the Forecast's) keeps the button in the empty area at every
// width, and once that is gone has an icon beside the title on a phone (`title`), which adds no row
const props = defineProps<{
  place: 'header' | 'empty' | 'title'
  /** Something is chosen, so that the empty area is gone */
  chosen?: boolean
  still?: boolean
}>()
const emit = defineEmits<{ press: [] }>()

const { t } = useI18n()
const phone = usePhone()
const shown = computed(() => {
  if (props.place === 'title')
    return phone.value && props.chosen
  if (props.place === 'empty')
    return props.still || !phone.value
  return props.still ? !phone.value && props.chosen : phone.value || props.chosen
})
const quiet = computed(() => props.place === 'header' && !(phone.value && !props.chosen))
</script>

<template>
  <UButton
    v-if="shown && place === 'title'"
    icon="i-ph-play"
    color="neutral"
    variant="ghost"
    class="min-h-11 min-w-11 shrink-0 justify-center"
    :aria-label="t('tour.start')"
    :title="t('tour.start')"
    data-testid="tour-start"
    @click="emit('press')"
  />
  <UButton
    v-else-if="shown"
    :label="t('tour.start')"
    icon="i-ph-play"
    :size="place === 'header' ? 'sm' : undefined"
    :variant="quiet ? 'link' : 'solid'"
    :class="place === 'empty' ? 'mt-4' : quiet ? 'px-0' : ''"
    data-testid="tour-start"
    @click="emit('press')"
  />
</template>
