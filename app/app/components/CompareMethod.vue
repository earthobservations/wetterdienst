<script setup lang="ts">
import { compareMethod as textsDe } from '~~/i18n/compare/de'
import { compareMethod as textsEn } from '~~/i18n/compare/en'
import { fill, textLanguageOf } from '~/utils/ask/method-text'
import { ESTIMATE_HEIGHT_WARNING_M, ESTIMATE_RADIUS_KM } from '~/utils/compare-estimate'
import { MAX_PERIOD_YEARS, MIN_SHARED_YEARS } from '~/utils/compare-rollup'
import { PLACE_REACH_KM } from '~/utils/place-stations'

// How the comparison's figures are made (GH-4826): the long text of the method, in German and English as the other long texts of the methods are (a reader of another
// language sees English, with a note; one of Low German or Luxembourgish German). It is the section `#compare` of the page of the methods and, closed, a disclosure of the
// comparison itself, so the page says its own rules where they are used, and the server sends the words to a reader who has no script.
defineProps<{
  /** Where the text stands: a section of the page of the methods (a heading of its own with an anchor), or the text under the comparison */
  variant: 'section' | 'inline'
}>()

const { t, locale } = useI18n()
const language = computed(() => textLanguageOf(locale.value))
const texts = computed(() => language.value === 'de' ? textsDe : textsEn)
const own = computed(() => locale.value === 'de' || locale.value === 'en')
const lang = computed(() => own.value ? undefined : language.value)
const note = computed(() => own.value ? undefined : t(language.value === 'de' ? 'measurement.untranslatedDe' : 'measurement.untranslatedEn'))
const numbers = computed(() => ({ min: MIN_SHARED_YEARS, max: MAX_PERIOD_YEARS, reach: PLACE_REACH_KM, radius: ESTIMATE_RADIUS_KM, warn: ESTIMATE_HEIGHT_WARNING_M }))
</script>

<template>
  <article
    :id="variant === 'section' ? 'compare' : undefined"
    :aria-labelledby="variant === 'section' ? 'compare-title' : undefined"
    class="rounded-xl bg-default p-5 ring ring-default sm:p-6"
    data-testid="compare-method"
  >
    <h3 v-if="variant === 'section'" id="compare-title" tabindex="-1" :lang="lang" class="text-xl font-bold text-highlighted focus-visible:outline-none">
      {{ texts.title }}
    </h3>
    <p v-if="note" class="mt-2 text-sm text-muted">
      {{ note }}
    </p>
    <p :lang="lang" class="mt-2 text-gray-600 dark:text-gray-400">
      {{ texts.summary }}
    </p>
    <section v-for="section in texts.sections" :id="variant === 'section' ? section.id : undefined" :key="section.id" class="mt-4">
      <component :is="variant === 'section' ? 'h4' : 'h3'" :lang="lang" class="font-bold text-highlighted">
        {{ section.title }}
      </component>
      <p v-for="(paragraph, index) in section.paragraphs" :key="index" :lang="lang" class="mt-1 text-gray-600 dark:text-gray-400">
        {{ fill(paragraph, numbers) }}
      </p>
    </section>
  </article>
</template>
