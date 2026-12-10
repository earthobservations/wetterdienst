<script setup lang="ts">
import { inSection, REFERENCE_MENU } from '~/utils/sections'

// The reference of the wide header (GH-3518): the providers, the glossary, the measurement and methods pages, the API and the documentation (GH-4672), each with the sentence that
// says what it is for. A disclosure of links (`useNavDisclosure`, which the "More" menu of the tools shares).
const { t } = useI18n()
const localePath = useAppLocalePath()
const pagePath = usePagePath()
const root = useTemplateRef<HTMLElement>('root')
const trigger = useTemplateRef<HTMLButtonElement>('trigger')
const { open, panelId, onFocusout } = useNavDisclosure(root, trigger)

const current = computed(() => REFERENCE_MENU.some(section => inSection(section, pagePath.value)))
</script>

<template>
  <div ref="root" class="relative" @focusout="onFocusout">
    <button
      ref="trigger"
      type="button"
      class="nav-tab"
      :data-current="current || undefined"
      :aria-current="current ? 'true' : undefined"
      :aria-expanded="open"
      :aria-controls="open ? panelId : undefined"
      @click="open = !open"
    >
      <span class="nav-label" :data-text="t('shell.reference')">{{ t('shell.reference') }}</span>
      <UIcon name="i-ph-caret-down" class="size-4 shrink-0 transition-transform duration-200" :class="open ? 'rotate-180' : ''" />
    </button>
    <div
      v-if="open"
      :id="panelId"
      class="reference-panel absolute start-0 top-full z-50 mt-2 w-[24rem] max-w-[calc(100vw-2rem)] rounded-xl bg-default p-2 ring ring-default shadow-xl"
    >
      <ul class="flex flex-col gap-0.5">
        <li v-for="section in REFERENCE_MENU" :key="section.key">
          <NuxtLink
            :to="localePath(section.to)"
            class="flex items-start gap-3 rounded-lg p-3 hover:bg-elevated aria-[current=page]:bg-elevated"
            :aria-current="inSection(section, pagePath) ? 'page' : undefined"
            @click="open = false"
          >
            <ToolTile tile="navy" :icon="section.icon" size="2.25rem" />
            <span class="min-w-0">
              <span class="block font-semibold text-highlighted">{{ t(section.label) }}</span>
              <span class="block text-sm text-muted leading-snug">{{ t(section.description!) }}</span>
            </span>
          </NuxtLink>
        </li>
      </ul>
    </div>
  </div>
</template>

<style>
@media (prefers-reduced-motion: no-preference) {
  .reference-panel {
    animation: reference-in 160ms var(--ease-out-soft);
    transform-origin: top left;
  }
}
@keyframes reference-in {
  from {
    opacity: 0;
    transform: translateY(-4px) scale(0.98);
  }
}
</style>
