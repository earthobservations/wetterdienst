<script setup lang="ts">
import type { ExampleTool } from '~/utils/examples'
import { EXAMPLES } from '~/utils/examples'

// "Try an example" (GH-4789): a few links above a tool that has nothing chosen. Not for a reader who has saved places, who knows the way. The tool
// says when nothing is chosen (`v-if`). Nothing is asked of the server before a press.
const props = defineProps<{ tool: ExampleTool }>()

const { t } = useI18n()
const localePath = useAppLocalePath()
const { places } = useSavedPlaces()
const { press } = useExampleRun()
const arrive = useExampleArrival()
const labelId = useId()

function onClick(event: MouseEvent) {
  // a new tab or window is the browser's, and presses nothing here
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
    return
  press(props.tool)
  arrive()
}
</script>

<template>
  <!-- a group, not a navigation landmark: the page has one, the header's -->
  <div v-if="!places.length" role="group" :aria-labelledby="labelId" class="flex flex-wrap items-center gap-2" data-testid="tool-examples" data-print="hide">
    <span :id="labelId" class="text-sm text-muted">{{ t('toolExamples.label') }}</span>
    <ul class="contents">
      <li v-for="example in EXAMPLES[tool]" :key="example.key">
        <UButton :to="localePath(example.to)" color="neutral" variant="outline" class="min-h-11 rounded-full px-4 text-start" @click="onClick">
          {{ t(`toolExamples.${tool}.${example.key}`) }}
        </UButton>
      </li>
    </ul>
  </div>
</template>
