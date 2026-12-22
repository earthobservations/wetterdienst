<script setup lang="ts">
// The Retry of a failure's notice (GH-4964), as the app's other Retry buttons are (`common.retry`, the arrow, a small outline button). While
// what it repeats is under way it stays where it is and keeps its focus, says so (`aria-busy`, a turning icon) and answers no second press: the
// request is made once. It is `aria-disabled` and not `disabled`, which would take the focus away from a keyboard or screen reader user.
defineProps<{ busy?: boolean }>()
const emit = defineEmits<{ retry: [] }>()
const { t } = useI18n()
</script>

<template>
  <UButton
    :label="t('common.retry')"
    :icon="busy ? 'i-ph-circle-notch' : 'i-ph-arrow-clockwise'"
    size="sm"
    color="neutral"
    variant="outline"
    class="max-w-full"
    :class="busy ? 'opacity-70 [&_svg]:animate-spin' : ''"
    :aria-disabled="busy ? 'true' : undefined"
    :aria-busy="busy ? 'true' : undefined"
    @click="busy || emit('retry')"
  />
</template>
