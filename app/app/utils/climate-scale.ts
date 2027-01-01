import { niceStep } from './compare-chart'

// The one vertical scale of the climate chart (GH-4791): temperature on the left, precipitation on the right, both zeros on one line. The usual form
// (Walter and Lieth, school atlases) sets 10 °C level with 20 mm. With much rain that scale squeezes the temperatures, so the ratio is the smallest of the
// steps below at which the temperatures still take at least a third of the height, and the page says which it is.

/** Millimetres level with one degree: 10 °C = 20, 40, 100, 200, 400 or 1000 mm, the usual one first */
export const RAIN_PER_DEGREE = [2, 4, 10, 20, 40, 100] as const
export const MIN_TEMPERATURE_SHARE = 1 / 3

export interface ClimateScale {
  min: number
  max: number
  /** Temperatures the gridlines stand at; the rain of a gridline is its tick times `ratio`, where the tick is not below zero */
  ticks: number[]
  ratio: number
}

export function climateScale(temperatures: readonly (number | null)[], rain: readonly (number | null)[]): ClimateScale {
  const warm = temperatures.filter((value): value is number => value !== null)
  const wet = rain.filter((value): value is number => value !== null)
  const low = Math.min(0, ...warm)
  const high = Math.max(0, ...warm)
  const most = Math.max(0, ...wet)
  const at = (ratio: number): ClimateScale & { share: number } => {
    const top = Math.max(high, most / ratio, 10)
    const step = Math.max(5, niceStep(top - low, 6))
    const min = Math.floor(low / step) * step
    const max = Math.ceil(top / step) * step
    const ticks = Array.from({ length: Math.round((max - min) / step) + 1 }, (_, index) => min + index * step)
    // how much of the height the temperatures and the zero they stand on take
    const share = warm.length ? (high - low) / (max - min) : 1
    return { min, max, ticks, ratio, share }
  }
  const scales = RAIN_PER_DEGREE.map(at)
  // where no step gives them the third (temperatures all near zero on an axis of 10 °C at least), the usual one of those that give them the most
  return scales.find(scale => scale.share >= MIN_TEMPERATURE_SHARE) ?? scales.reduce((best, scale) => scale.share > best.share ? scale : best)
}
