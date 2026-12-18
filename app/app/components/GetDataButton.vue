<script setup lang="ts">
import type { DataRequest } from '~/utils/data-request'

// The button "Get this data" (GH-4801) beside what a tool shows of the data. It is the whole of the feature that a tool loads: the dialog, the snippets and the
// citation are one chunk (`GetThisData.vue`, a lazy component) that the first press asks for, so that no tool's first load has more than this button, and no
// request is made on the page's load. The request is kept as it was at the press: the dialog describes what the reader asked, not what is chosen while it is open.
defineOptions({ inheritAttrs: false })

const props = defineProps<{
  /** The request behind what is shown, or null where there is none (the button is then disabled) */
  request: DataRequest | null
  /** The stations of the request by name, for the citation */
  stations?: { id: string, name: string | null }[]
  disabled?: boolean
  size?: 'xs' | 'sm'
  /** The button as wide as its place (a column of buttons) */
  block?: boolean
}>()

const { t } = useI18n()
const toast = useToast()
const open = ref(false)
const shown = shallowRef<{ request: DataRequest, stations: { id: string, name: string | null }[] } | null>(null)

// the dialog's code, a file of its own that the first press asks for (as `LazyGetThisData` does): where it cannot be loaded (a tab left open across a deploy, a network
// that dropped) the press says so and the next one asks again, which a component that failed once would not
const Dialog = defineAsyncComponent({
  loader: () => import('~/components/GetThisData.vue'),
  onError: (_error, _retry, fail) => {
    shown.value = null
    open.value = false
    toast.add({
      title: t('getData.notLoaded'),
      color: 'error',
      actions: [{ label: t('common.reloadPage'), icon: 'i-ph-arrows-clockwise', onClick: () => reloadNuxtApp({ force: true }) }],
    })
    fail()
  },
})

function show() {
  if (!props.request)
    return
  shown.value = { request: structuredClone(toRaw(props.request)), stations: props.stations ? props.stations.map(station => ({ ...station })) : [] }
  open.value = true
}
</script>

<template>
  <UButton
    v-bind="$attrs"
    type="button"
    :size="size ?? 'xs'"
    variant="ghost"
    icon="i-ph-code"
    :label="t('getData.button')"
    :block="block"
    :disabled="disabled || !request"
    data-print="hide"
    data-testid="get-data-button"
    @click="show"
  />
  <Dialog v-if="shown" v-model:open="open" :request="shown.request" :stations="shown.stations" />
</template>
