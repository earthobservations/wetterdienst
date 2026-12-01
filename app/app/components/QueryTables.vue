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
  <section class="query-tables" aria-labelledby="query-tables-title" data-testid="query-tables">
    <h2 id="query-tables-title" class="query-card-title">
      <UIcon name="i-ph-table" class="size-5" aria-hidden="true" />
      {{ t('queryPage.tablesTitle') }}
    </h2>
    <div class="px-3 pb-2">
      <label :for="filterId" class="sr-only">{{ t('queryPage.filterLabel') }}</label>
      <UInput :id="filterId" v-model="filter" icon="i-ph-magnifying-glass" size="sm" class="w-full" :placeholder="t('queryPage.filterPlaceholder')" data-testid="query-filter" />
      <p v-if="needle" class="mt-1 text-xs text-muted">
        {{ t('queryPage.filterHint') }}
      </p>
    </div>
    <ul class="query-tree" data-testid="query-tree">
      <li v-for="node in providers" :key="node.provider">
        <button type="button" class="query-node" :aria-expanded="shown(node.provider)" @click="toggle(node.provider)">
          <UIcon :name="shown(node.provider) ? 'i-ph-caret-down' : 'i-ph-caret-right'" class="size-4 shrink-0" aria-hidden="true" />
          <span class="font-semibold">{{ node.provider }}</span>
          <span class="query-count">{{ node.networks.length }}</span>
        </button>
        <ul v-if="shown(node.provider)" class="query-level">
          <li v-for="entry in node.networks" :key="entry.key">
            <button type="button" class="query-node" :aria-expanded="shown(entry.key)" @click="toggle(entry.key, entry.network, entry.key)">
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
                <li v-if="entry.network.datasets === null" class="query-note" role="status">
                  {{ t('queryPage.loadingDatasets') }}
                </li>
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
      <li v-if="!providers.length" class="query-note" role="status">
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
