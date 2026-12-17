import { describe, expect, it } from 'vitest'
import { barOf, linePath, monthScale, niceStep, tickDigits, yOf } from '../../app/utils/compare-chart'

// The scale and the marks of a month chart of the comparison (GH-4826)

describe('the step of a scale', () => {
  it('is 1, 2 or 5 times a power of ten', () => {
    expect(niceStep(100, 4)).toBe(20)
    expect(niceStep(18, 4)).toBe(5)
    expect(niceStep(1000, 4)).toBe(200)
    expect(niceStep(0.9, 4)).toBe(0.2)
  })
})

describe('the scale of a chart', () => {
  it('starts bars at zero and ends at a round number above the highest bar', () => {
    const scale = monthScale([49.5, 80.1, 61, null, 90.3], true)
    expect(scale.min).toBe(0)
    expect(scale.max).toBe(100)
    expect(scale.ticks).toEqual([0, 20, 40, 60, 80, 100])
  })

  it('lets a line start below the data, at a round number, and reach zero only where the data does', () => {
    const scale = monthScale([-1.3, 0.4, 8.2, 17.9, 18.6, 9.4], false)
    expect(scale.min).toBe(-5)
    expect(scale.max).toBe(20)
    expect(scale.ticks).toEqual([-5, 0, 5, 10, 15, 20])
    const warm = monthScale([8.2, 17.9, 18.6], false)
    // 10.4 over four intervals is a step of 2: the scale starts at 8, the round number below 8.2
    expect(warm.ticks).toEqual([8, 10, 12, 14, 16, 18, 20])
  })

  it('covers the highest and the lowest value, whatever they are', () => {
    for (const values of [[0.1, 0.2], [-30, 40], [1000, 1200], [3, 3], [0, 0]]) {
      const scale = monthScale(values, false)
      expect(scale.min).toBeLessThanOrEqual(Math.min(...values))
      expect(scale.max).toBeGreaterThanOrEqual(Math.max(...values))
      expect(scale.max).toBeGreaterThan(scale.min)
    }
  })

  it('has a scale for no value at all', () => {
    expect(monthScale([null, null], true)).toEqual({ min: 0, max: 1, ticks: [0, 1] })
  })

  it('has no float error in its ticks', () => {
    // step 0.1: 0.1 + 0.2 would be 0.30000000000000004
    expect(monthScale([0.1, 0.7], false).ticks).toEqual([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7])
  })
})

describe('the digits of the ticks', () => {
  it('are those of the step, so that no two ticks read alike', () => {
    expect(tickDigits(monthScale([0, 0.1], true))).toBe(2)
    const small = monthScale([0, 0.1, 0.05], true)
    const written = small.ticks.map(tick => tick.toFixed(tickDigits(small)))
    expect(new Set(written).size).toBe(written.length)
    expect(tickDigits(monthScale([0, 9], true))).toBe(0)
    expect(tickDigits(monthScale([0.2, 3.9], false))).toBe(0)
    expect(tickDigits(monthScale([0.5, 1.9], false))).toBe(1)
  })
})

describe('the marks', () => {
  const scale = { min: 0, max: 100, ticks: [0, 100] }
  it('puts the larger value higher: a smaller y', () => {
    expect(yOf(0, scale, 10, 80)).toBe(90)
    expect(yOf(100, scale, 10, 80)).toBe(10)
    expect(yOf(50, scale, 10, 80)).toBe(50)
  })

  it('draws a bar from the baseline up to its value', () => {
    expect(barOf(50, scale, 10, 80)).toEqual({ y: 50, height: 40 })
    expect(barOf(0, scale, 10, 80)).toEqual({ y: 90, height: 0 })
  })

  it('draws a bar below the zero line down from it', () => {
    const both = { min: -50, max: 50, ticks: [-50, 0, 50] }
    expect(barOf(-25, both, 0, 100)).toEqual({ y: 50, height: 25 })
  })

  it('breaks the line at a month that has no value', () => {
    const x = [0, 10, 20, 30, 40]
    expect(linePath([1, 2, null, 4, 5], x, value => 100 - value)).toBe('M0.0 99.0L10.0 98.0M30.0 96.0L40.0 95.0')
    expect(linePath([null, null], x, value => value)).toBe('')
  })
})
