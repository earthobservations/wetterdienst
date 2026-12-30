// The geometry of the small month charts of the comparison (GH-4826): the scale of a chart and the points of its marks, as numbers, so that the drawing is a
// template over them and a test reads them. A chart is twelve months of two to four sides: for a total (rain, sunshine, days) bars side by
// side where there are two and marks on stems where there are more, a line with a marker for each month for a mean (a temperature). A missing month is a gap, never a zero.

export interface ChartScale {
  min: number
  max: number
  /** The values the axis is labelled at, from `min` to `max` */
  ticks: number[]
}

/** The step of a scale that is 1, 2 or 5 times a power of ten and gives about `count` intervals over `span` */
export function niceStep(span: number, count: number): number {
  const raw = span / Math.max(1, count)
  const power = 10 ** Math.floor(Math.log10(raw))
  const fraction = raw / power
  // the nearest of 1, 2, 5 and 10 times the power: the step is never more than half as large again as the one asked for
  const nice = fraction < 1.5 ? 1 : fraction < 3 ? 2 : fraction < 7 ? 5 : 10
  return nice * power
}

/**
 * The scale of a chart over the values it draws: round numbers that hold them all. A chart of bars always starts at 0 (a bar's length is its
 * value); a chart of lines starts at the lowest round number below the data, and reaches 0 only where the data does.
 */
export function monthScale(values: readonly (number | null)[], bars: boolean, count = 4): ChartScale {
  const present = values.filter((value): value is number => value !== null && Number.isFinite(value))
  if (!present.length)
    return { min: 0, max: 1, ticks: [0, 1] }
  let low = Math.min(...present)
  let high = Math.max(...present)
  if (bars) {
    low = Math.min(0, low)
    high = Math.max(0, high)
  }
  if (high === low) {
    // a flat line has no span to scale: a step either way
    high += 1
    low -= bars ? 0 : 1
  }
  const step = niceStep(high - low, count)
  const min = Math.floor(low / step) * step
  const max = Math.ceil(high / step) * step
  const ticks: number[] = []
  // the ticks are multiples of the step, summed as integers of it so that no float error shows (0.1 + 0.2)
  for (let index = 0; index <= Math.round((max - min) / step); index++)
    ticks.push(Number((min + index * step).toFixed(10)))
  return { min: ticks[0]!, max: ticks.at(-1)!, ticks }
}

/** The decimals the ticks of a scale are written with: those of their step (a step of 0.05 needs two), none for a step of a whole number */
export function tickDigits(scale: ChartScale): number {
  const step = (scale.ticks[1] ?? 1) - (scale.ticks[0] ?? 0)
  return step >= 1 || step <= 0 ? 0 : Math.min(3, Math.ceil(-Math.log10(step) - 1e-9))
}

/** The vertical position of a value in a plot `top` to `top + height` (the larger value is higher on the page, so a smaller y) */
export function yOf(value: number, scale: ChartScale, top: number, height: number): number {
  return top + height - ((value - scale.min) / (scale.max - scale.min)) * height
}

/**
 * The path of a line through the months that have a value: a gap in the data breaks the line (a new `M`), so that a line is never drawn across
 * a month that has none. The months are the points `x[index]` of their own.
 */
export function linePath(values: readonly (number | null)[], x: readonly number[], y: (value: number) => number): string {
  let path = ''
  let drawing = false
  values.forEach((value, index) => {
    if (value === null || !Number.isFinite(value)) {
      drawing = false
      return
    }
    path += `${drawing ? 'L' : 'M'}${x[index]!.toFixed(1)} ${y(value).toFixed(1)}`
    drawing = true
  })
  return path
}

/** A bar from the baseline (the zero of the scale, or its bottom) to the value: its top and its height, which is not negative */
export function barOf(value: number, scale: ChartScale, top: number, height: number): { y: number, height: number } {
  const baseline = yOf(Math.min(Math.max(0, scale.min), scale.max), scale, top, height)
  const end = yOf(value, scale, top, height)
  return { y: Math.min(baseline, end), height: Math.abs(baseline - end) }
}
