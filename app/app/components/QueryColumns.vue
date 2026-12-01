<script setup lang="ts">
import type { ColumnSummary } from '~/utils/query-engine'
import { summaryEstimate, summaryFigure } from '~/utils/query-summary'

// The statistics of the result's columns (GH-4554): DuckDB's `SUMMARIZE` of the result, a card for each column (so that it never needs the
// page to scroll sideways): its type, how many rows and how many of them have no value, the extremes, the mean and the spread of a number,
// and about how many different values it has.
const props = defineProps<{
  /** Null while it is read */
  summary: ColumnSummary[] | null
  failed: boolean
}>()

const { t } = useI18n()
const formatLanguage = useFormatLanguage()
const nf = computed(() => new Intl.NumberFormat(formatLanguage.value))
const rows = computed(() => (props.summary ?? []).map((column) => {
  const figure = (value: string | null) => summaryFigure(value, column.type, formatLanguage.value)
  // the mean and the spread are doubles, whatever the column
  const estimate = (value: string | null) => summaryEstimate(value, column.type, formatLanguage.value)
  return {
    column,
    facts: [
      { key: 'count', value: nf.value.format(column.count) },
      { key: 'nulls', value: `${nf.value.format(column.nulls)} (${percent(column.nullPercent)})` },
      // counted where the result is small enough, else DuckDB's estimate, which says so
      { key: 'distinct', value: column.distinct === null ? '' : `${column.distinctExact ? '' : '≈ '}${nf.value.format(column.distinct)}` },
      { key: 'min', value: figure(column.min) },
      { key: 'max', value: figure(column.max) },
      { key: 'mean', value: estimate(column.mean) },
      { key: 'std', value: estimate(column.std) },
    ].filter(fact => fact.value !== ''),
  }
}))

function percent(value: number): string {
  return `${new Intl.NumberFormat(formatLanguage.value, { maximumFractionDigits: 3 }).format(value)} %`.replace(/ /g, '\u00A0')
}
</script>

<template>
  <div class="query-columns" data-testid="query-columns">
    <p v-if="failed" class="query-columns-note" role="alert">
      {{ t('queryPage.columns.failed') }}
    </p>
    <p v-else-if="!summary" class="query-columns-note" role="status">
      <UIcon name="i-ph-circle-notch" class="size-4 motion-safe:animate-spin" aria-hidden="true" />
      {{ t('queryPage.columns.loading') }}
    </p>
    <ul v-else class="query-columns-grid">
      <li v-for="{ column, facts } in rows" :key="column.name" class="query-column-card" data-testid="query-column-card">
        <h3 class="query-column-name">
          <span class="font-mono">{{ column.name }}</span>{{ ' ' }}<span class="query-column-type">{{ column.type }}</span>
        </h3>
        <dl class="query-column-facts">
          <template v-for="fact in facts" :key="fact.key">
            <dt>{{ t(`queryPage.columns.${fact.key}`) }}</dt>
            <dd>{{ fact.value }}</dd>
          </template>
        </dl>
      </li>
    </ul>
  </div>
</template>

<style>
.query-columns {
  padding: 0.75rem;
}
.query-columns-note {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.9375rem;
  color: var(--ui-text);
}
.query-columns-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 16rem), 1fr));
  gap: 0.625rem;
}
.query-column-card {
  min-width: 0;
  padding: 0.625rem 0.75rem;
  border: 1px solid var(--ui-border);
  border-radius: calc(var(--ui-radius) * 2);
  background: var(--ui-bg);
}
.query-column-name {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.25rem 0.5rem;
  margin-bottom: 0.375rem;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--ui-text-highlighted);
  overflow-wrap: anywhere;
}
.query-column-type {
  padding: 0.0625rem 0.5rem;
  border-radius: 999px;
  background: var(--ui-bg-elevated);
  font-size: 0.75rem;
  font-weight: 600;
  color: var(--ui-text);
}
.query-column-facts {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.125rem 0.75rem;
  font-size: 0.8125rem;
}
.query-column-facts dt {
  color: var(--ui-text-muted);
}
.query-column-facts dd {
  text-align: end;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
  color: var(--ui-text-highlighted);
}
</style>
