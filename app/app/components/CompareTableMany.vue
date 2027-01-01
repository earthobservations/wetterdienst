<script setup lang="ts">
import type { SideFacts, SummaryRow } from '~/utils/compare-report'

// The summary table of three or four sides (GH-4871). On a wide screen one table with the measures as rows and the sides as columns, each value with its difference
// from the reference under it. Below 640 px four columns of values do not fit beside the measures, so there is one block for each measure with the sides as rows:
// value and difference beside each other. The two are the same figures; only one is in the page at a time.
const props = defineProps<{
  caption: string
  sides: readonly SideFacts[]
  reference: number
  rows: readonly SummaryRow[]
  /** A measure with no figure is its note alone, with no cells of dashes (GH-5367) */
  shortGaps?: boolean
}>()

const { t } = useI18n()
const narrow = useMediaQuery('(max-width: 639px)')

/** The difference of a side of a row from the reference, or nothing for the reference itself */
const differenceOf = (row: SummaryRow, side: number) => row.differences.find(entry => entry.minuend === side)
const base = computed(() => props.sides[props.reference]!)
const nbsp = '\u00A0'
const unitAfter = (row: SummaryRow) => row.differenceUnit === row.unit ? '' : `${nbsp}${row.differenceUnit}`
</script>

<template>
  <div class="relative overflow-x-auto" role="region" tabindex="0" :aria-label="caption">
    <table class="w-full text-sm" data-testid="compare-table">
      <caption class="sr-only">
        {{ caption }}
      </caption>
      <template v-if="narrow">
        <thead>
          <tr class="border-b border-default text-left text-xs">
            <th scope="col" class="py-2 pe-2 font-semibold">
              {{ t('compare.table.station') }}
            </th>
            <th scope="col" class="px-2 py-2 text-right font-semibold">
              {{ t('compare.table.value') }}
            </th>
            <th scope="col" class="py-2 ps-2 text-right font-semibold">
              {{ t('compare.table.from', { letter: base.letter }) }}
            </th>
          </tr>
        </thead>
        <tbody v-for="row in rows" :key="row.measure" :data-testid="`compare-row-${row.measure}`">
          <tr>
            <th scope="rowgroup" colspan="3" class="pt-4 pb-1 text-left font-normal">
              <span class="font-medium">{{ row.label }}</span>
              {{ ' ' }}
              <span v-if="row.values || !shortGaps" class="text-xs text-muted">({{ row.unit }})</span>
              <span v-if="row.note" class="mt-0.5 block text-xs text-toned" :data-testid="`compare-note-${row.measure}`">{{ row.note }}</span>
            </th>
          </tr>
          <tr v-for="(side, index) in row.values || !shortGaps ? sides : []" :key="side.letter" class="border-b border-default align-top">
            <th scope="row" class="py-1.5 pe-2 text-left font-normal">
              <CompareKey :side="side.letter" :name="side.name" class="text-xs" />
            </th>
            <td class="px-2 py-1.5 text-right tabular-nums">
              <span v-if="row.noEstimate?.[index]" class="text-xs text-toned">{{ t('compare.estimate.cell') }}</span>
              <template v-else-if="row.values">
                {{ row.values[index] }}
              </template>
              <template v-else>
                <span aria-hidden="true" class="text-muted">–</span><span class="sr-only">{{ t('compare.row.noFigure') }}</span>
              </template>
            </td>
            <td class="py-1.5 ps-2 text-right font-medium tabular-nums">
              <template v-if="differenceOf(row, index)">
                <span aria-hidden="true">{{ differenceOf(row, index)!.text }}{{ unitAfter(row) }}</span>
                <span class="sr-only">{{ differenceOf(row, index)!.speech }}</span>
              </template>
              <span v-else-if="index === reference" class="text-xs font-normal text-muted">{{ t('compare.referenceTag') }}</span>
              <template v-else>
                <span aria-hidden="true" class="font-normal text-muted">–</span><span class="sr-only">{{ t('compare.row.noFigure') }}</span>
              </template>
            </td>
          </tr>
        </tbody>
      </template>
      <template v-else>
        <thead>
          <tr class="border-b border-default text-left">
            <th scope="col" class="py-2 pe-2 font-semibold">
              {{ t('compare.table.measure') }}
            </th>
            <th v-for="(side, index) in sides" :key="side.letter" scope="col" class="px-1.5 py-2 text-right align-bottom font-semibold">
              <CompareKey :side="side.letter" :name="side.name" class="flex-col items-end gap-0.5 text-xs [&>span:last-child]:text-right" />
              <span class="block text-xs font-normal text-muted">{{ index === reference ? t('compare.referenceTag') : `${side.letter} − ${base.letter}` }}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.measure" class="border-b border-default align-top" :data-testid="`compare-row-${row.measure}`">
            <th scope="row" class="py-2 pe-2 text-left font-normal [hyphens:auto] [overflow-wrap:anywhere]">
              <span class="block font-medium">{{ row.label }}</span>
              <span v-if="row.values || !shortGaps" class="block text-xs text-muted">{{ row.unit }}</span>
              <span v-if="row.note && (row.values || !shortGaps)" class="mt-0.5 block text-xs text-toned" :data-testid="`compare-note-${row.measure}`">{{ row.note }}</span>
            </th>
            <td v-if="!row.values && shortGaps" :colspan="sides.length" class="px-1.5 py-2 text-right text-xs text-toned" :data-testid="`compare-note-${row.measure}`">
              {{ row.note }}
            </td>
            <td v-for="(side, index) in !row.values && shortGaps ? [] : sides" :key="side.letter" class="px-1.5 py-2 text-right tabular-nums" :data-testid="`compare-cell-${side.letter.toLowerCase()}`">
              <span v-if="row.noEstimate?.[index]" class="text-xs text-toned">{{ t('compare.estimate.cell') }}</span>
              <template v-else-if="row.values">
                <span class="block">{{ row.values[index] }}</span>
                <span v-if="differenceOf(row, index)" class="block text-xs font-medium whitespace-nowrap">
                  <span aria-hidden="true">{{ differenceOf(row, index)!.text }}{{ unitAfter(row) }}</span>
                  <span class="sr-only">{{ differenceOf(row, index)!.speech }}</span>
                </span>
              </template>
              <template v-else>
                <span aria-hidden="true" class="text-muted">–</span><span class="sr-only">{{ t('compare.row.noFigure') }}</span>
              </template>
            </td>
          </tr>
        </tbody>
      </template>
    </table>
  </div>
</template>
