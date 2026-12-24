import type { ChipEnv } from '../../app/utils/ask/chip'
import { describe, expect, it } from 'vitest'
import { day } from '../../app/utils/ask/chips/day'
import { rain } from '../../app/utils/ask/chips/rain'

// Drizzle is not drawn as a downpour (GH-4870): the rain answers give their chart a least top, in the unit they are written in, and write an amount under 0.1 with
// a second decimal.

const env = {
  t: (key: string, values?: Record<string, unknown>) => values ? `${key} ${Object.values(values).join(' ')}` : key,
  place: { name: 'Kiel' },
  number: (value: number, digits = 1) => value.toFixed(digits),
  percent: (value: number) => `${value}`,
  unitText: (unit: string) => unit,
  dayText: (day: string) => day,
} as unknown as ChipEnv

const tomorrow = (unit: string) => ({ verdict: 'no', day: '2026-12-25', total: 0.03, unit, wetHours: 0, maxChance: null, wettest: { hour: 14, amount: 0.02 }, hours: [] })
const loaded = { far: false, point: { station_id: '1', name: 'Kiel' }, readings: [], units: {} }

describe('the rain of tomorrow', () => {
  it('has an hour of 1 mm as the least top of its chart, in the unit of the answer', () => {
    expect(rain.present(tomorrow('mm') as never, loaded as never, env, {}).chart!.floor).toBe(1)
    expect(rain.present(tomorrow('l/m²') as never, loaded as never, env, {}).chart!.floor).toBe(1)
  })

  it('writes an amount under 0.1 with two decimals', () => {
    const { details } = rain.present(tomorrow('mm') as never, loaded as never, env, {})
    expect(details).toEqual(['ask.rain.total 0.03 mm', 'ask.rain.wettest 14 15 0.02 mm'])
  })
})

describe('the rain of a day', () => {
  it('has 5 mm as the least top of its chart', () => {
    const result = { measure: 'rain', answer: { day: '2025-12-26', verdict: 'dry', amount: 0.04, unit: 'mm', bars: [] } }
    const view = day.present(result as never, {} as never, env, {})
    expect(view.chart!.floor).toBe(5)
    expect(view.details).toEqual(['ask.day.rain.detail 0.04 mm'])
  })
})
