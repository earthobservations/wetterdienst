import type { ParameterFact } from './value-details'
import { field, fieldText } from './values-export'

/**
 * The units of the values shown (GH-4868), from the answer's own `metadata.parameters`, never from a parameter's name. A row names its parameter canonically or, with
 * plain-language labels off, as its source does, and a wide-shaped row has a column for each. A dimensionless one (`-`) has no unit to write.
 */

/** The unit of a parameter of a dataset, by either of its names; `undefined` for none */
export function unitLookup(facts: readonly ParameterFact[]): (dataset: unknown, parameter: unknown) => string | undefined {
  const units = new Map<string, string>()
  for (const fact of facts) {
    const symbol = fact.unit_symbol
    if (!symbol || symbol === '-')
      continue
    units.set(`${fact.dataset}/${fact.name}`, symbol)
    if (fact.name_original)
      units.set(`${fact.dataset}/${fact.name_original}`, symbol)
  }
  return (dataset, parameter) => units.get(`${fieldText(dataset)}/${fieldText(parameter)}`)
}

export interface TableUnits {
  /** The one unit of every value of the long shape's `value` column; `null` where they differ, or none is known */
  value: string | null
  /** Whether the values differ in unit, which a column of its own then says row by row */
  perRow: boolean
  /** The columns of the wide shape that hold a parameter's values, each with its unit */
  columns: ReadonlyMap<string, string>
  /** Each parameter in the rows that has a unit, as the rows name it, in the order they come */
  parameters: [name: string, unit: string][]
}

export function tableUnits(rows: readonly object[], facts: readonly ParameterFact[]): TableUnits {
  const unitOf = unitLookup(facts)
  const parameters = new Map<string, string>()
  const columns = new Map<string, string>()
  const ofValues = new Set<string | undefined>()
  const seen = new Set<string>()
  for (const row of rows) {
    const dataset = field(row, 'dataset')
    const parameter = field(row, 'parameter')
    if (typeof parameter === 'string') {
      const unit = unitOf(dataset, parameter)
      ofValues.add(unit)
      if (unit)
        parameters.set(parameter, unit)
      continue
    }
    // wide: each column is looked up once for each dataset
    for (const column in row) {
      const key = `${fieldText(dataset)}/${column}`
      if (seen.has(key))
        continue
      seen.add(key)
      const unit = unitOf(dataset, column)
      if (unit) {
        columns.set(column, unit)
        parameters.set(column, unit)
      }
    }
  }
  const [first] = ofValues
  return {
    value: ofValues.size === 1 ? first ?? null : null,
    perRow: ofValues.size > 1 && parameters.size > 0,
    columns,
    parameters: [...parameters],
  }
}
