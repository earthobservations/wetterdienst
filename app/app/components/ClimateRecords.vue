<script setup lang="ts">
import type { ClimateMonths, Month } from '~/utils/climate-model'
import type { Year } from '~/utils/climate-records'
import type { Reference } from '~/utils/climate-rules'
import { normalsOf } from '~/utils/climate-model'
import { annualValues, finished, leftOut, rankRecords, shownDifference, shownValue } from '~/utils/climate-records'
import { annualOf, yearsNeeded } from '~/utils/climate-rules'
import { formatNumber, formatSigned } from '~/utils/format'

// The records of a station (GH-4791): the warmest, coldest and wettest years and months of its record, and how far each is from the average of the reference
// period.
const props = defineProps<{
  months: ClimateMonths
  reference: Reference
  /** The provider did not deliver everything: what is missing is then no fact about the station */
  partial: boolean
}>()

const { t } = useI18n()
const formatLanguage = useFormatLanguage()

const referenceName = computed(() => props.reference === 'all' ? t('climate.wholeRecord') : props.reference.replace('-', '–'))
const monthName = (month: number) => new Intl.DateTimeFormat(formatLanguage.value, { month: 'short', timeZone: 'UTC' }).format(Date.UTC(2001, month - 1, 1))

const KINDS = {
  temperature: { id: 'mean', kind: 'mean', digits: 1, unit: '°C' },
  precipitation: { id: 'precipitation', kind: 'sum', digits: 0, unit: 'mm' },
} as const
type Quantity = keyof typeof KINDS
const LISTS = [
  { id: 'warmest', of: 'temperature', direction: -1 },
  { id: 'coldest', of: 'temperature', direction: 1 },
  { id: 'wettest', of: 'precipitation', direction: -1 },
] as const

const records = computed(() => {
  const normals = normalsOf(props.months, props.reference)
  const of = (quantity: Quantity) => {
    const { id, kind, digits, unit } = KINDS[quantity]
    const months = props.months.series[id]
    const years = annualValues(months, kind)
    const monthly = normals[id].map(one => one.value)
    const write = (value: number) => `${formatNumber(value, formatLanguage.value, digits)}\u00A0${unit}`
    const difference = (value: number, normal: number | null) => normal === null ? '–' : `${formatSigned(shownDifference(value, normal, digits), formatLanguage.value, digits)}\u00A0${unit}`
    // a series the station never read has no group at all, and is no gap of the record; one whose every month lacks days is
    return { months, years, monthly, annual: annualOf(monthly, kind), had: months.length > 0, write, difference, digits }
  }
  return { temperature: of('temperature'), precipitation: of('precipitation') }
})

interface List { id: string, when: string, rows: string[][] }
const groups = computed(() => {
  const yearly: List[] = []
  const monthly: List[] = []
  for (const { id, of, direction } of LISTS) {
    const { months, years, monthly: normals, annual, write, difference, digits } = records.value[of]
    const today = new Date()
    // a dry year or month is no "wettest" one, and a desert would tie hundreds of them
    const rows = <T extends Month | Year>(items: T[], name: (item: T) => string, normal: (item: T) => number | null) =>
      rankRecords(finished(items, today).filter(item => id !== 'wettest' || (item.value !== null && shownValue(item.value, digits) > 0)), direction, digits).map(({ rank, item }) => [String(rank), name(item), write(item.value!), difference(item.value!, normal(item))])
    yearly.push({ id: `${id}Years`, when: t('climate.year'), rows: rows(years, item => String(item.year), () => annual) })
    monthly.push({ id: `${id}Months`, when: t('climate.month'), rows: rows(months, item => `${monthName(item.month)} ${item.year}`, item => normals[item.month - 1]!) })
  }
  return [yearly, monthly].map(lists => lists.filter(list => list.rows.length)).filter(lists => lists.length)
})

const spanOf = (years: number[]) => years.length ? { from: Math.min(...years), to: Math.max(...years) } : null
const spans = computed(() => {
  const today = new Date()
  return (Object.keys(KINDS) as Quantity[]).map((quantity) => {
    const years = finished(records.value[quantity].months, today).filter(month => month.value !== null).map(month => month.year)
    return { quantity, span: spanOf(years) }
  })
})
const span = computed(() => spanOf(spans.value.flatMap(one => one.span ? [one.span.from, one.span.to] : [])))
// temperature and precipitation can start and end in different years, which the heading's alone would hide
const differing = computed(() => {
  const had = spans.value.filter(one => one.span)
  if (new Set(had.map(one => `${one.span!.from}-${one.span!.to}`)).size < 2)
    return ''
  return had.map(one => `${t(one.quantity === 'temperature' ? 'climate.temperatureName' : 'climate.series.precipitation')}${t('common.colon')} ${one.span!.from}–${one.span!.to}`).join(' · ')
})
/** Whether a difference is a dash for want of an average */
const undetermined = computed(() => groups.value.some(lists => lists.some(list => list.rows.some(row => row[3] === '–'))))

const yearList = (years: number[]) => years.length > 12 ? `${years.slice(0, 12).join(', ')} … (${years.length})` : years.join(', ')
const left = computed(() => {
  const today = new Date()
  return (Object.keys(KINDS) as Quantity[]).flatMap((quantity) => {
    const { months, years, had } = records.value[quantity]
    if (!had)
      return []
    const gaps = leftOut(months, years, today)
    const what = t(quantity === 'temperature' ? 'climate.temperatureName' : 'climate.series.precipitation')
    return [
      ...(gaps.years.length ? [t('climate.leftYears', { years: yearList(gaps.years) }, gaps.years.length)] : []),
      ...(gaps.months ? [t('climate.leftMonths', { count: gaps.months }, gaps.months)] : []),
    ].map(text => `${what}${t('common.colon')} ${text}`)
  })
})
</script>

<template>
  <p v-if="!span && !partial" role="status" class="text-sm">
    {{ t('climate.nothing') }}
  </p>
  <template v-else-if="span">
    <div>
      <h2 class="text-lg font-bold">
        {{ t('climate.recordsTitle', span) }}
      </h2>
      <p v-if="differing" class="text-sm" data-testid="climate-records-spans">
        {{ differing }}
      </p>
      <p class="text-sm text-muted">
        {{ reference === 'all' ? t('climate.recordsNoteAll') : t('climate.recordsNote', { period: referenceName }) }}
      </p>
      <p v-if="months.method === 'midpoint'" class="text-sm text-muted">
        {{ t('climate.midpointNote') }}
      </p>
    </div>
    <p v-if="undetermined && !partial" role="status" class="text-sm">
      {{ reference === 'all' ? t('climate.noDifferenceAll', { needed: yearsNeeded(reference) }) : t('climate.noDifference', { period: referenceName, needed: yearsNeeded(reference) }) }}
    </p>
    <div v-for="(lists, at) in groups" :key="at" class="grid grid-cols-1 items-start gap-6 md:grid-cols-2 xl:grid-cols-3">
      <section v-for="list in lists" :key="list.id" class="min-w-0" :data-testid="`climate-records-${list.id}`">
        <h3 class="font-semibold">
          {{ t(`climate.records.${list.id}`) }}
        </h3>
        <table class="climate-ranks mt-1 w-full text-sm">
          <caption class="sr-only">
            {{ t(`climate.records.${list.id}`) }}
          </caption>
          <thead>
            <tr>
              <th scope="col">
                {{ t('climate.rank') }}
              </th>
              <th scope="col">
                {{ list.when }}
              </th>
              <th scope="col" class="num">
                {{ t('climate.value') }}
              </th>
              <th scope="col" class="num">
                {{ t('climate.difference') }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in list.rows" :key="row[1]">
              <td>{{ row[0] }}</td>
              <th scope="row">
                {{ row[1] }}
              </th>
              <td class="num">
                {{ row[2] }}
              </td>
              <td class="num text-muted">
                {{ row[3] }}
              </td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
    <div v-if="!partial" class="text-sm text-muted" data-testid="climate-left-out">
      <p v-if="!left.length">
        {{ t('climate.nothingLeftOut') }}
      </p>
      <template v-else>
        <p>{{ t('climate.leftOut') }}</p>
        <ul class="list-disc ps-5">
          <li v-for="line in left" :key="line">
            {{ line }}
          </li>
        </ul>
      </template>
    </div>
  </template>
</template>

<style scoped>
.climate-ranks th, .climate-ranks td { padding: 0.25rem 0.375rem; text-align: start; border-bottom: 1px solid var(--ui-border); }
.climate-ranks thead th { font-size: 0.75rem; font-weight: 600; color: var(--ui-text-muted); }
.climate-ranks tbody th { font-weight: 600; }
.climate-ranks .num { text-align: end; font-variant-numeric: tabular-nums; white-space: nowrap; }
</style>
