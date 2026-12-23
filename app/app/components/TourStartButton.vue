<script setup lang="ts">
// "Show me how" (GH-5035), where a tool has it: in the empty area of the tool on a wide window, and in the page header on
// a phone, or once there is no empty area, there as a link
const props = defineProps<{
  place: 'header' | 'empty'
  /** Something is chosen, so that the empty area is gone */
  chosen?: boolean
}>()
const emit = defineEmits<{ press: [] }>()

const { t } = useI18n()
const phone = usePhone()
const shown = computed(() => props.place === 'header' ? phone.value || props.chosen : !phone.value)
const quiet = computed(() => props.place === 'header' && !(phone.value && !props.chosen))
</script>

<template>
  <UButton
    v-if="shown"
    :label="t('tour.start')"
    icon="i-ph-play"
    :size="place === 'header' ? 'sm' : undefined"
    :variant="quiet ? 'link' : 'solid'"
    :class="place === 'empty' ? 'mt-4' : quiet ? 'px-0' : ''"
    data-testid="tour-start"
    @click="emit('press')"
  />
</template>
