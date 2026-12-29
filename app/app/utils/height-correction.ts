// How the backend brings a station's reading to the elevation asked about (GH-5204), repeated so that the Explorer's table can show the values an
// estimate was weighed from (`reduce_to_elevation`, core/util.py). The quantities and their rates are the backend's, which a test holds them to
// (`tests/test_app_height_correction.py`). Pure.

import table from './height-correction.json'

/** By a rate per metre, in the values' own unit, or by the barometric formula, which is a factor */
export type HeightCorrection = { kind: 'rate', perMetre: number } | { kind: 'barometric' }

/** A step of one kelvin in the units a temperature is answered in */
const STEPS: Record<string, number> = { '°C': 1, 'K': 1, '°F': 1.8 }

/** What brings a quantity of the canonical name, in the unit of the symbol, to another height; null where nothing here can repeat it */
export function heightCorrection(name: string, unit: string): HeightCorrection | null {
  if (table.barometric.includes(name))
    return { kind: 'barometric' }
  const rate = (table.lapse_rates as Record<string, number>)[name]
  const step = STEPS[unit]
  return rate !== undefined && step !== undefined ? { kind: 'rate', perMetre: rate * step } : null
}

/** The pressure of the standard atmosphere at an elevation, as a share of that at sea level */
const pressureShare = (elevation: number) => (1 - 2.25577e-5 * elevation) ** 5.25588

/** A reading taken at `from` metres as it reads at `to` metres, to four decimals as the backend answers: a difference of nothing is 0, not 1.8e-15 */
export function broughtTo(correction: HeightCorrection, reading: number, from: number, to: number): number {
  const value = correction.kind === 'barometric'
    ? reading * (pressureShare(to) / pressureShare(from))
    : reading - correction.perMetre * (to - from)
  // + 0: no "-0"
  return Math.round(value * 1e4) / 1e4 + 0
}
