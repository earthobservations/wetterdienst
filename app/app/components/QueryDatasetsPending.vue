<script setup lang="ts">
// The datasets of a network in the Query page's tables while they are not there (GH-4981): the loading line, or, where the read failed, that it failed with its Retry. The notice stays while its Retry is under
// way, so that the button keeps the focus; a Retry that works hands it on to the network's entry, above the datasets; and it is asked again when the connection returns (GH-4866).
const props = defineProps<{
  /** The datasets are not there yet: false renders nothing */
  pending: boolean
  failed: boolean
  retry: () => Promise<unknown> | void
  /** Where the focus goes once the datasets have come */
  target: () => HTMLElement | null | undefined
}>()

const { t } = useI18n()
const { busy, retry: again } = useRetry(() => props.retry())
const noticeShown = computed(() => props.pending && (props.failed || busy.value))
const notice = useTemplateRef<HTMLElement>('notice')
useRetryWhenOnline(() => props.pending && props.failed, again)
useFocusAfterRetry(noticeShown, notice, () => props.target())
</script>

<template>
  <li v-if="noticeShown" ref="notice" class="query-note flex flex-wrap items-center gap-x-3 gap-y-1" data-testid="query-datasets-failed">
    <!-- mounted anew for each failure, so that a Retry that fails too is announced again -->
    <span v-if="!busy" role="alert" class="text-error">{{ t('queryPage.datasetsFailed') }}</span>
    <RetryButton :busy="busy" data-testid="query-datasets-retry" @retry="again" />
  </li>
  <li v-else-if="pending" class="query-note" role="status">
    {{ t('queryPage.loadingDatasets') }}
  </li>
</template>
