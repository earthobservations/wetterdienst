<script setup lang="ts">
import type { Component } from 'vue'
import type { TourStep } from '~/composables/useGuidedTour'
import GuidedTour from '~/components/GuidedTour.vue'

// A tool's tour (GH-5035). It shows the example in a copy of the tool of its own, while the reader's is set aside as it
// is (the tool's page): their choices, result and view are there when the tour ends, however it ends. The copy writes
// neither the address nor anything the app remembers. A tool's tour is loaded when it is asked for, and not before.
//
// The copy takes `example` and `fetch-scope`, and exposes what its steps read and `tourRetry()`, which asks again in
// place for what failed or is slow, and says whether it did.
const props = defineProps<{
  tool: Component
  /** The query of the example, as a shared link has it */
  example: Record<string, string>
  /** The steps, over the copy of the tool */
  steps: (tool: () => any) => TourStep[]
}>()
const emit = defineEmits<{ end: [] }>()

const copy = shallowRef<{ tourRetry: () => boolean } | null>(null)
// another one is another copy of the tool, which asks for everything anew
const attempt = ref(0)
const all = computed(() => props.steps(() => copy.value))

function retry() {
  // what the copy cannot ask for again by itself: a new copy asks for the lists that failed. A list shared with the
  // reader's tool is left alone, which a refresh that fails would leave without it
  if (!copy.value?.tourRetry())
    attempt.value++
}
</script>

<template>
  <!-- the copy is for the tour alone: the page behind the hint -->
  <component :is="tool" :key="attempt" ref="copy" :example="example" :fetch-scope="`tour-${attempt}`" />
  <GuidedTour :steps="all" @end="emit('end')" @retry="retry" />
</template>
