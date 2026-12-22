<script setup lang="ts">
import type { QueryCatalog, QueryNetwork } from '~/utils/query-catalog'
import { STATIONS_TABLE, writtenName } from '~/utils/query-catalog'

// The tables of the Query page (GH-4554): the providers, their networks, and for each network `stations` and its datasets with their
// parameters, as a tree of disclosures. A name (`wetterdienst.dwd.observation.daily.climate_summary`) is put into the query at the cursor
// by its button, a dataset's long table (`….long`) by the button beside it, and a parameter, which is a column of the dataset's table,
// by its name. The datasets of a network are read
// when it is opened (`GET /api/coverage`), so the filter finds a dataset or a parameter only of the networks that were opened, and
// says so.
const props = defineProps<{
  catalog: QueryCatalog
  /** Whether the networks are there, on their way, or could not be read (GH-4866): a list that could not be read says so, with a Retry, and is no "Nothing matches" */
  providersState?: 'ready' | 'loading' | 'failed'
  /** What the Retry of the notice that the networks could not be read does */
  reloadProviders?: () => Promise<unknown>
  /** The networks whose datasets could not be read, by key */
  failedNetworks?: Record<string, true>
  /** Reads the datasets of a network again (the Retry of one that failed) */
  loadNetwork?: (key: string) => Promise<unknown>
}>()

const emit = defineEmits<{
  /** A name for the query: a table's, or a parameter's column */
  insert: [text: string]
  /** A network is opened and its datasets are not read */
  open: [key: string]
}>()

const { t } = useI18n()
const filter = ref('')
const filterId = useId()
const filterInput = useTemplateRef<{ inputRef?: HTMLInputElement | null }>('filterInput')

// The networks could not be read (GH-4866): said, with a Retry that asks again, and asked again when the connection returns. The notice stays while its Retry is under way (the
// button keeps the focus) and a Retry that works hands the focus to the filter, which the tables below it now fill
const providersFailed = computed(() => props.providersState === 'failed')
const { busy: reloading, retry: retryProviders } = useRetry(() => props.reloadProviders?.())
const noticeShown = computed(() => providersFailed.value || reloading.value)
const notice = useTemplateRef<HTMLElement>('notice')
useRetryWhenOnline(() => providersFailed.value, retryProviders)
useFocusAfterRetry(noticeShown, notice, () => filterInput.value?.inputRef)
// the notice's text is mounted anew for each failure, so that a Retry that fails too is announced again
const failures = ref(0)
watch(providersFailed, (failed) => {
  if (failed)
    failures.value++
})
const open = ref(new Set<string>())

const needle = computed(() => filter.value.trim().toLowerCase())
/** A dataset's key matches as it is (`daily/climate_summary`) and as it is written in a name (`daily.climate_summary`) */
const keyMatches = (key: string) => [key, key.replace('/', '.')].some(form => form.toLowerCase().includes(needle.value))

interface ProviderNode {
  provider: string
  networks: { key: string, network: QueryNetwork, matches: boolean }[]
}

const providers = computed<ProviderNode[]>(() => {
  const byProvider = new Map<string, ProviderNode>()
  for (const [key, network] of Object.entries(props.catalog)) {
    const node = byProvider.get(network.provider) ?? { provider: network.provider, networks: [] }
    node.networks.push({ key, network, matches: true })
    byProvider.set(network.provider, node)
  }
  const all = [...byProvider.values()].sort((a, b) => a.provider.localeCompare(b.provider))
  if (!needle.value)
    return all
  const matched = (network: QueryNetwork) => [network.provider, network.network].some(name => name.includes(needle.value))
    || (network.datasets ?? []).some(dataset => keyMatches(dataset.key) || dataset.parameters.some(parameter => parameter.name.includes(needle.value)))
  return all
    .map(node => ({ ...node, networks: node.networks.filter(entry => matched(entry.network)) }))
    .filter(node => node.networks.length)
})

function toggle(id: string, network?: QueryNetwork, key?: string) {
  const next = new Set(open.value)
  if (next.has(id))
    next.delete(id)
  else
    next.add(id)
  open.value = next
  if (network && key && network.datasets === null && next.has(id))
    emit('open', key)
}

const tables = useTemplateRef<HTMLElement>('tables')
/** The entry of a network in the list, which its datasets hang from */
const networkButton = (key: string) => tables.value?.querySelector<HTMLElement>(`[data-network="${key}"]`)

/** A level is shown open where it is, or where the filter is on and something below it matches */
const shown = (id: string) => open.value.has(id) || needle.value !== ''

function datasetsOf(network: QueryNetwork) {
  if (!network.datasets)
    return []
  if (!needle.value || [network.provider, network.network].some(name => name.includes(needle.value)))
    return network.datasets
  return network.datasets.filter(dataset => keyMatches(dataset.key) || dataset.parameters.some(parameter => parameter.name.includes(needle.value)))
}
</script>

<template>
  <section ref="tables" class="query-tables" aria-labelledby="query-tables-title" data-testid="query-tables">
    <h2 id="query-tables-title" class="query-card-title">
      <UIcon name="i-ph-table" class="size-5" aria-hidden="true" />
      {{ t('queryPage.tablesTitle') }}
    </h2>
    <div class="px-3 pb-2">
      <label :for="filterId" class="sr-only">{{ t('queryPage.filterLabel') }}</label>
      <UInput :id="filterId" ref="filterInput" v-model="filter" icon="i-ph-magnifying-glass" size="sm" class="w-full" :placeholder="t('queryPage.filterPlaceholder')" data-testid="query-filter" />
      <p v-if="needle" class="mt-1 text-xs text-muted">
        {{ t('queryPage.filterHint') }}
      </p>
    </div>
    <!-- the networks could not be read: the tables are not missing, they are not there (GH-4866) -->
    <div v-if="noticeShown" ref="notice" class="query-failed" data-testid="query-tables-failed">
      <p v-if="!reloading" :key="failures" role="alert" class="text-sm text-error" data-testid="query-tables-failed-text">
        {{ t('queryPage.tablesFailed') }}
      </p>
      <RetryButton :busy="reloading" data-testid="query-tables-retry" @retry="retryProviders" />
    </div>
    <ul v-else class="query-tree" data-testid="query-tree">
      <li v-for="node in providers" :key="node.provider">
        <button type="button" class="query-node" :aria-expanded="shown(node.provider)" @click="toggle(node.provider)">
          <UIcon :name="shown(node.provider) ? 'i-ph-caret-down' : 'i-ph-caret-right'" class="size-4 shrink-0" aria-hidden="true" />
          <span class="font-semibold">{{ node.provider }}</span>
          <span class="query-count">{{ node.networks.length }}</span>
        </button>
        <ul v-if="shown(node.provider)" class="query-level">
          <li v-for="entry in node.networks" :key="entry.key">
            <button type="button" class="query-node" :data-network="entry.key" :aria-expanded="shown(entry.key)" @click="toggle(entry.key, entry.network, entry.key)">
              <UIcon :name="shown(entry.key) ? 'i-ph-caret-down' : 'i-ph-caret-right'" class="size-4 shrink-0" aria-hidden="true" />
              <span>{{ entry.network.network }}</span>
              <span class="query-count">{{ entry.network.kind }}</span>
            </button>
            <ul v-if="shown(entry.key)" class="query-level">
              <li v-if="!entry.network.usable" class="query-note">
                {{ t('queryPage.needsCredentials') }}
              </li>
              <template v-else>
                <li>
                  <button type="button" class="query-table" :title="t('queryPage.insertTable', { name: STATIONS_TABLE })" @click="emit('insert', writtenName(entry.network.provider, entry.network.network, {}))">
                    <span class="font-mono">{{ STATIONS_TABLE }}</span>
                  </button>
                </li>
                <QueryDatasetsPending
                  :pending="entry.network.datasets === null"
                  :failed="!!failedNetworks?.[entry.key]"
                  :retry="() => loadNetwork?.(entry.key)"
                  :target="() => networkButton(entry.key)"
                />
                <li v-for="dataset in datasetsOf(entry.network)" :key="dataset.key">
                  <div class="flex items-center">
                    <button type="button" class="query-table grow" :title="t('queryPage.insertTable', { name: writtenName(entry.network.provider, entry.network.network, { dataset: dataset.key }) })" @click="emit('insert', writtenName(entry.network.provider, entry.network.network, { dataset: dataset.key }))">
                      <span class="font-mono">{{ dataset.key.replace('/', '.') }}</span>
                    </button>
                    <button type="button" class="query-more" :title="t('queryPage.insertLong', { name: writtenName(entry.network.provider, entry.network.network, { dataset: dataset.key, shape: 'long' }) })" :aria-label="t('queryPage.insertLong', { name: writtenName(entry.network.provider, entry.network.network, { dataset: dataset.key, shape: 'long' }) })" @click="emit('insert', writtenName(entry.network.provider, entry.network.network, { dataset: dataset.key, shape: 'long' }))">
                      <span>{{ t('queryPage.longLabel') }}</span>
                    </button>
                    <button type="button" class="query-more" :aria-expanded="open.has(`${entry.key}/${dataset.key}`)" :aria-label="t('queryPage.parametersOf', { name: dataset.key, count: dataset.parameters.length })" @click="toggle(`${entry.key}/${dataset.key}`)">
                      <span>{{ dataset.parameters.length }}</span>
                      <UIcon :name="open.has(`${entry.key}/${dataset.key}`) ? 'i-ph-caret-up' : 'i-ph-caret-down'" class="size-3.5" aria-hidden="true" />
                    </button>
                  </div>
                  <ul v-if="open.has(`${entry.key}/${dataset.key}`)" class="query-level">
                    <li v-for="parameter in dataset.parameters" :key="parameter.name">
                      <button type="button" class="query-table" :title="parameter.description || t('queryPage.insertParameter', { name: parameter.name })" @click="emit('insert', parameter.name)">
                        <span class="font-mono">{{ parameter.name }}</span>
                        <span v-if="parameter.unit" class="query-count">{{ parameter.unit }}</span>
                      </button>
                    </li>
                  </ul>
                </li>
              </template>
            </ul>
          </li>
        </ul>
      </li>
      <li v-if="!providers.length && providersState === 'loading'" class="query-note" role="status">
        {{ t('queryPage.loadingTables') }}
      </li>
      <li v-else-if="!providers.length" class="query-note" role="status">
        {{ t('queryPage.nothingMatches') }}
      </li>
    </ul>
  </section>
</template>

<style>
.query-tables {
  display: flex;
  flex-direction: column;
  min-width: 0;
  border: 1px solid var(--ui-border);
  border-radius: calc(var(--ui-radius) * 2.5);
  background: var(--ui-bg);
  overflow: hidden;
}
.query-card-title {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.75rem 0.875rem 0.5rem;
  font-size: 0.8125rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--ui-text-muted);
}
.query-failed {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 0.75rem;
  padding: 0.25rem 0.875rem 0.875rem;
}
.query-tree {
  padding: 0 0.5rem 0.75rem;
  font-size: 0.875rem;
  overflow: auto;
  max-height: 34rem;
}
.query-level {
  padding-inline-start: 1rem;
}
.query-node,
.query-table {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  width: 100%;
  min-height: 1.75rem;
  padding: 0.125rem 0.375rem;
  border-radius: 0.375rem;
  text-align: start;
  color: var(--ui-text);
}
.query-node:hover,
.query-table:hover,
.query-more:hover {
  background: var(--ui-bg-elevated);
  color: var(--ui-text-highlighted);
}
.query-table {
  overflow-wrap: anywhere;
}
.query-count {
  margin-inline-start: auto;
  padding-inline-start: 0.5rem;
  font-size: 0.75rem;
  color: var(--ui-text-muted);
}
.query-more {
  display: flex;
  align-items: center;
  gap: 0.125rem;
  flex-shrink: 0;
  min-height: 1.75rem;
  padding: 0.125rem 0.375rem;
  border-radius: 0.375rem;
  font-size: 0.75rem;
  color: var(--ui-text-muted);
}
.query-note {
  padding: 0.25rem 0.5rem;
  font-size: 0.8125rem;
  color: var(--ui-text-muted);
}
</style>
