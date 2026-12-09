<script setup lang="ts">
// What stands where a tool will be, in the server's page and until the browser's script has started the tool (GH-4668): the tools are the
// browser's alone (`<ClientOnly>` in each tool's page), so the page the server sends has the header, the About and this. It keeps the room the
// tool takes up to a first approximation, so the footer does not jump when the tool comes.
const { t } = useI18n()
</script>

<template>
  <div class="page-body">
    <div class="tool-loading" role="status" aria-busy="true" data-testid="tool-loading">
      <UIcon name="i-ph-circle-notch" class="size-6 animate-spin" aria-hidden="true" />
      <span>{{ t('common.loading') }}</span>
    </div>
  </div>
</template>

<style>
.tool-loading {
  display: flex;
  min-height: 28rem;
  align-items: center;
  justify-content: center;
  gap: 0.75rem;
  color: var(--ui-text-muted);
}
</style>
