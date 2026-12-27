import type { XY } from '../../app/utils/natural-neighbour'
import { describe, expect, it } from 'vitest'
import { naturalNeighbourWeights } from '../../app/utils/natural-neighbour'
import recorded from '../fixtures/natural-neighbour.json'

// The port of the backend's natural neighbour weights (GH-5191), held to what the Python function gives for the same stations: the fixture is
// written by `tests/core/test_natural_neighbour.py` of the backend, which also holds it to the function.
const cases = recorded as unknown as { name: string, point: XY, stations: XY[], weights: number[] | null }[]

describe('naturalNeighbourWeights', () => {
  it('has the cases of each kind to hold', () => {
    expect(cases.length).toBeGreaterThan(100)
    expect(cases.some(item => item.weights === null)).toBe(true)
  })

  it.each(cases)('gives the weights of the backend: $name', ({ point, stations, weights }) => {
    const found = naturalNeighbourWeights(stations, point)
    if (weights === null) {
      expect(found).toBeNull()
      return
    }
    expect(found).toHaveLength(weights.length)
    weights.forEach((weight, index) => expect(found![index]).toBeCloseTo(weight, 8))
  })
})
