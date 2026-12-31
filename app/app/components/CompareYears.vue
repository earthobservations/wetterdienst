<script setup lang="ts">
import type { SideFacts } from '~/utils/compare-report'
import type { MeasureRollup } from '~/utils/compare-rollup'
import { COMPARE_MEASURES } from '~/utils/compare-measures'
import { measureLabel, monthNames } from '~/utils/compare-report'

// How many years stand behind each monthly figure of a GHCN comparison (GH-5367): per station the years with a valid month, and the years all have, which the
// figure is made of. Closed until it is asked for.
const props = defineProps<{
  sides: readonly SideFacts[]
  rollups: readonly MeasureRollup[]
}>()

const { t } = useI18n()
const formatLanguage = useFormatLanguage()
const chosen = ref(props.rollups.find(rollup => !rollup.usable)?.measure ?? props.rollups[0]!.measure)
const items = computed(() => props.rollups.map(rollup => ({ value: rollup.measure, label: measureLabel(COMPARE_MEASURES.find(measure => measure.id === rollup.measure)!, t, 'month') })))
const rollup = computed(() => props.rollups.find(entry => entry.measure === chosen.value) ?? props.rollups[0]!)
const months = computed(() => monthNames(formatLanguage.value, 'short'))
</script>

<template>
  <details class="rounded-lg border border-default" data-testid="compare-years-behind">
    <summary class="flex min-h-11 cursor-pointer items-center gap-2 px-3 text-sm font-medium">
      <UIcon name="i-ph-calendar-check" class="size-4 shrink-0" aria-hidden="true" />
      {{ t('compare.ghcn.yearsTitle') }}
    </summary>
    <div class="flex flex-col gap-3 border-t border-default p-3">
      <p class="text-sm text-muted">
        {{ t('compare.ghcn.yearsText', { needed: rollup.needed! }) }}
      </p>
      <USelect v-model="chosen" :items="items" :aria-label="t('compare.table.measure')" class="w-full sm:w-96" />
      <div class="relative overflow-x-auto" role="region" tabindex="0" :aria-label="t('compare.ghcn.yearsTitle')">
        <table class="w-full text-sm">
          <thead>
            <tr class="border-b border-default">
              <th scope="col" class="py-1.5 pe-2 text-left font-semibold">
                {{ t('compare.table.month') }}
              </th>
              <th v-for="side in sides" :key="side.letter" scope="col" class="px-2 py-1.5 text-right font-semibold">
                <CompareKey :side="side.letter" :name="side.name" class="flex-col items-end gap-0.5 text-xs" />
              </th>
              <th scope="col" class="py-1.5 ps-2 text-right align-bottom text-xs font-semibold">
                {{ t('compare.ghcn.common') }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(month, index) in months" :key="month" class="border-b border-default">
              <th scope="row" class="py-1 pe-2 text-left font-normal">
                {{ month }}
              </th>
              <td v-for="(side, at) in sides" :key="side.letter" class="px-2 py-1 text-right tabular-nums">
                {{ rollup.sideMonthYears![at]![index] }}
              </td>
              <td class="py-1 ps-2 text-right tabular-nums" :class="rollup.commonMonthYears![index]! < rollup.needed! ? 'font-semibold text-error' : ''">
                {{ rollup.commonMonthYears![index] }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </details>
</template>
