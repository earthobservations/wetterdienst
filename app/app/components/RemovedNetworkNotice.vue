<script setup lang="ts">
// A link or an address that names a river network the backend removed in 0.212.0 (GH-5282) is told so, with the way to the documentation's passage on river data
import { RIVER_DATA } from '#shared/utils/docs-redirects'

const props = defineProps<{ name: string }>()
const { t } = useI18n()
</script>

<template>
  <UAlert
    data-testid="removed-network"
    color="warning"
    variant="subtle"
    icon="i-ph-info"
    :title="t('removedNetwork.text', { name: props.name })"
    :actions="[{ label: t('removedNetwork.link'), to: RIVER_DATA, color: 'neutral', variant: 'outline', size: 'sm', class: 'max-w-full h-auto', ui: { label: 'whitespace-normal text-clip text-left' } }]"
  />
</template>
