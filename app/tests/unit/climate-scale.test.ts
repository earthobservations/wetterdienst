import { describe, expect, it } from 'vitest'
import { climateScale, RAIN_PER_DEGREE } from '../../app/utils/climate-scale'

// The one vertical scale of the climate chart (GH-4791): both zeros on one line, 10 °C level with 20 mm unless that squeezes the temperatures.

describe('the scale of the climate chart', () => {
  it('is the usual one where the temperatures have room', () => {
    // Hamburg-like: up to 23 °C and 82 mm
    const scale = climateScale([-0.5, 2, 23.2], [40, 82])
    expect(scale.ratio).toBe(2)
    expect(scale.min).toBeLessThanOrEqual(-0.5)
    expect(scale.max).toBeGreaterThanOrEqual(41)
    expect(scale.ticks).toContain(0)
    expect(scale.ticks[0]).toBe(scale.min)
    expect(scale.ticks.at(-1)).toBe(scale.max)
  })

  it('takes a larger step of rain per degree where the rain would squeeze the temperatures', () => {
    // Conakry-like: about 28 °C and 1,400 mm
    const temperatures = [25, 28, 32]
    const scale = climateScale(temperatures, [0, 1400])
    expect(scale.ratio).toBeGreaterThan(2)
    expect(RAIN_PER_DEGREE).toContain(scale.ratio)
    expect(scale.max * scale.ratio).toBeGreaterThanOrEqual(1400)
    expect((32 - scale.min) / (scale.max - scale.min)).toBeGreaterThanOrEqual(1 / 3)
  })

  it('holds frost below zero and rain from zero', () => {
    const scale = climateScale([-42, 5], [10])
    expect(scale.min).toBeLessThanOrEqual(-42)
    expect(scale.ticks).toContain(0)
  })

  it('has a scale for a station of rain alone, and for one of nothing', () => {
    expect(climateScale([null], [500]).max * climateScale([null], [500]).ratio).toBeGreaterThanOrEqual(500)
    expect(climateScale([], []).ticks.length).toBeGreaterThan(1)
  })
})

describe('the third of the height', () => {
  it('is held by the temperatures themselves, not by the gridline above them', () => {
    for (const [low, high, rain] of [[10, 21, 240], [2, 31, 235], [12, 35, 895], [-5, 23, 500]] as const) {
      const scale = climateScale([low, high], [rain])
      expect((high - Math.min(0, low)) / (scale.max - scale.min), `${low} to ${high} °C, ${rain} mm`).toBeGreaterThanOrEqual(1 / 3)
    }
  })

  it('is given up for the usual step where no step can hold it', () => {
    expect(climateScale([1, 3], [15]).ratio).toBe(2)
  })
})
