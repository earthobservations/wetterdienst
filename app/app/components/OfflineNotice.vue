<script setup lang="ts">
// The one notice that the connection is gone (GH-4866), for every page: the browser's `offline` event shows it and `online` takes it away. The failures that come of it say what
// failed, in their own places, with their Retry, which asks again when the connection returns (`useRetryWhenOnline`); this says why, once.
const { t } = useI18n()
const online = useOnline()
</script>

<template>
  <!-- in the tree from the start, so that what it says is announced as it comes -->
  <div role="status" aria-live="polite" data-testid="offline-status">
    <div v-if="!online" class="frame">
      <p class="offline-notice" data-testid="offline-notice">
        <UIcon name="i-ph-wifi-slash" class="size-5 shrink-0" aria-hidden="true" />
        <span class="min-w-0">{{ t('common.offline') }}</span>
      </p>
    </div>
  </div>
</template>

<style>
.offline-notice {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-top: 0.75rem;
  padding: 0.5rem 0.875rem;
  border-radius: 0.75rem;
  border: 1px solid var(--ui-border-accented);
  background: var(--ui-bg-elevated);
  color: var(--ui-text-highlighted);
  font-size: 0.875rem;
  font-weight: 600;
}
@media (forced-colors: active) {
  .offline-notice {
    border-color: CanvasText;
  }
}
</style>
