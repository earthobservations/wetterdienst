<script setup lang="ts">
const { t, locale } = useI18n()
const { pick: pickLanguage } = useLanguage()
const localePath = useAppLocalePath()
const colorMode = useColorMode()

const languageItems = languageSelectItems()
const selectedLanguage = computed({
  get: () => locale.value,
  set: (v: string) => void pickLanguage(v),
})

const themeOptions = computed(() => [
  { value: 'system', label: t('settings.themeSystem'), icon: 'i-ph-monitor' },
  { value: 'light', label: t('settings.themeLight'), icon: 'i-ph-sun' },
  { value: 'dark', label: t('settings.themeDark'), icon: 'i-ph-moon' },
])
</script>

<template>
  <UPopover>
    <UButton
      icon="i-ph-gear-six"
      color="neutral"
      variant="ghost"
      class="max-sm:size-11 max-sm:justify-center"
      :aria-label="t('common.settings')"
    />

    <template #content>
      <div class="p-4 w-64 space-y-4">
        <!-- Language -->
        <div>
          <div class="text-xs font-medium text-gray-500 dark:text-gray-400 mb-1.5">
            {{ t('settings.language') }}
          </div>
          <USelect
            v-model="selectedLanguage"
            :items="languageItems"
            :aria-label="t('settings.language')"
            size="sm"
            class="w-full"
          />
        </div>

        <!-- Theme -->
        <div>
          <div class="text-xs font-medium text-gray-500 dark:text-gray-400 mb-1.5">
            {{ t('settings.theme') }}
          </div>
          <UFieldGroup role="group" :aria-label="t('settings.theme')" class="w-full">
            <UButton
              v-for="opt in themeOptions"
              :key="opt.value"
              :icon="opt.icon"
              size="sm"
              color="neutral"
              class="flex-1 justify-center"
              :aria-label="opt.label"
              :variant="colorMode.preference === opt.value ? 'solid' : 'ghost'"
              :aria-pressed="colorMode.preference === opt.value"
              @click="colorMode.preference = opt.value"
            />
          </UFieldGroup>
        </div>

        <USeparator />

        <UButton
          :to="localePath('/settings')"
          :label="t('settings.title')"
          icon="i-ph-sliders-horizontal"
          color="neutral"
          variant="ghost"
          size="sm"
          block
          trailing-icon="i-ph-caret-right"
        />
      </div>
    </template>
  </UPopover>
</template>
