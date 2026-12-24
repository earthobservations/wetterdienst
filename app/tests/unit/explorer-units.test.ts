import type { ParameterFact } from '../../app/utils/value-details'
import { describe, expect, it } from 'vitest'
import { tableUnits } from '../../app/utils/explorer-units'

const fact = (name: string, symbol: string | null, name_original?: string): ParameterFact => ({ dataset: 'climate_summary', name, name_original, unit_symbol: symbol })
const FACTS = [fact('temperature_air_mean_2m', '°F', 'tmk'), fact('precipitation_amount', 'in', 'rsk'), fact('precipitation_form', '-', 'rskf')]
const long = (parameter: string, value: number | null = 1) => ({ dataset: 'climate_summary', parameter, value })

describe('the units of the values shown (GH-4868)', () => {
  it('names one unit for a value column of one unit', () => {
    const units = tableUnits([long('temperature_air_mean_2m'), long('temperature_air_mean_2m', null)], FACTS)
    expect(units).toMatchObject({ value: '°F', perRow: false, parameters: [['temperature_air_mean_2m', '°F']] })
  })

  it('asks for a column where the units differ, a parameter with none among them', () => {
    expect(tableUnits([long('temperature_air_mean_2m'), long('precipitation_amount')], FACTS)).toMatchObject({ value: null, perRow: true })
    expect(tableUnits([long('temperature_air_mean_2m'), long('precipitation_form')], FACTS)).toMatchObject({ value: null, perRow: true, parameters: [['temperature_air_mean_2m', '°F']] })
  })

  it('takes a row by the source\'s name, and a wide row\'s columns', () => {
    expect(tableUnits([long('tmk')], FACTS).value).toBe('°F')
    const wide = tableUnits([{ dataset: 'climate_summary', tmk: 1, tmk_quality_flags: null, rsk: 0, rskf: 0 }], FACTS)
    expect([...wide.columns]).toEqual([['tmk', '°F'], ['rsk', 'in']])
    expect(wide).toMatchObject({ value: null, perRow: false })
  })

  it('names none without the answer\'s facts, and none for a column every object has', () => {
    const units = tableUnits([long('temperature_air_mean_2m'), { dataset: 'climate_summary', constructor: 1 }], [])
    expect(units).toMatchObject({ value: null, perRow: false, parameters: [] })
    expect(units.columns.get('constructor')).toBeUndefined()
  })
})
