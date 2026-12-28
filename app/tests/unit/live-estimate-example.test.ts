import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { dayView, firstDayOf, liveData, tableMarkdown, valuesRequest } from '../../app/utils/live-estimate'

// The recorded answers the live example of the documentation opens with (GH-5175, `scripts/record-live-estimate.mjs`): that they still have the
// shape the API's types say (the OpenAPI snapshot the types are made from), that the weights worked out from them give the values the backend
// answered, and that the tables of the pages, which GitHub and the served Markdown show, say the same.

const read = (path: string) => readFileSync(fileURLToPath(new URL(path, import.meta.url)), 'utf-8')
const recorded = JSON.parse(read('../../app/data/live-estimate-example.json'))
const schemas = JSON.parse(read('../../../tests/ui/openapi.snapshot.json')).components.schemas

interface Schema { $ref?: string, anyOf?: Schema[], type?: string, properties?: Record<string, Schema>, items?: Schema, additionalProperties?: unknown }

function resolve(schema: Schema): Schema {
  return schema.$ref ? resolve(schemas[schema.$ref.split('/').pop()!]) : schema
}

/** Whether a value is what the schema allows: its type, and no member of an object that the schema does not name */
function allows(schema: Schema, value: unknown): boolean {
  const found = resolve(schema)
  if (found.anyOf)
    return found.anyOf.some(one => allows(one, value))
  if (value === null)
    return found.type === 'null'
  if (Array.isArray(value))
    return found.type === 'array' && value.every(item => allows(found.items ?? {}, item))
  if (typeof value === 'object')
    return found.type === 'object' && Object.entries(value).every(([key, member]) => found.properties ? key in found.properties && allows(found.properties[key]!, member) : true)
  if (typeof value === 'number')
    return found.type === 'number' || (found.type === 'integer' && Number.isInteger(value))
  return found.type === typeof value
}

/** The schema of a member of an answer of an endpoint in JSON */
function member(path: string, name: string): Schema {
  const answer = JSON.parse(read('../../../tests/ui/openapi.snapshot.json')).paths[path].get.responses['200'].content['application/json'].schema
  const found = (answer.anyOf as Schema[]).map(resolve).find(schema => schema.properties?.values)!
  return found.properties![name]!
}

describe.each(['interpolation', 'summary'] as const)('the recorded %s', (mode) => {
  const example = recorded[mode]
  const path = mode === 'interpolation' ? '/api/v1/interpolate' : '/api/v1/summarize'
  const data = liveData(example.estimate, example.values)

  it('has the members and types of the API', () => {
    expect(allows(member(path, 'values'), example.estimate.values)).toBe(true)
    expect(allows(member(path, 'stations'), example.estimate.stations)).toBe(true)
    expect(allows(member('/api/v1/values', 'values'), example.values.values)).toBe(true)
    // a selection by a point also answers each station's `distance`, which the schema of `/values` does not name (GH-5180)
    const stations = example.values.stations.map(({ distance: _distance, ...station }: { distance?: number }) => station)
    expect(allows(member('/api/v1/values', 'stations'), stations)).toBe(true)
    expect(example.values.stations.every((station: { distance?: number }) => mode === 'interpolation' || typeof station.distance === 'number')).toBe(true)
  })

  it('has the readings of every station of the answer, and the stations the example asks for', () => {
    expect(data.estimates.length).toBeGreaterThan(20)
    for (const row of data.estimates) {
      for (const id of row.taken)
        expect(data.stations.map(s => s.id)).toContain(id)
    }
    // `/values` gives no row for a day without a reading, so the gaps are counted: Kahl/Main's two weeks of February 2009 and no other
    const gaps = data.stations.map(station => [station.name, data.estimates.filter(row => typeof data.readings[station.id]?.[row.date] !== 'number').length])
    expect(Object.fromEntries(gaps.filter(([, days]) => days))).toEqual(mode === 'summary' ? { 'Kahl/Main': 14 } : {})
    if (mode === 'interpolation')
      expect(valuesRequest(example.request, data.estimates[0]!.taken).query.stations!.split(',')).toHaveLength(4)
  })

  it('stands as text on the page as the app draws it on its first day', () => {
    const page = read(mode === 'interpolation' ? '../../../docs/usage/interpolation.md' : '../../../docs/usage/interpolation/method.md')
    expect(page).toContain(`<!-- live-estimate ${mode} -->`)
    expect(page).toContain(tableMarkdown(data, example.request, firstDayOf(data, example.request)))
  })
})

describe('the recorded interpolation', () => {
  const { request, estimate, values } = recorded.interpolation
  const data = liveData(estimate, values)

  it('is weighted on every day by the weights worked out from the positions', () => {
    for (const row of data.estimates) {
      const { shares } = dayView(data, request, row.date)
      expect(shares, row.date).not.toBeNull()
      expect(shares!.every(share => share.weight > 0), row.date).toBe(true)
      const sum = shares!.reduce((total, share) => total + share.weight * data.readings[share.id]![row.date]!, 0)
      expect(sum, row.date).toBeCloseTo(row.value!, 2)
    }
  })

  it('agrees with the values the page prints for the same point and days', () => {
    expect(data.estimates.slice(0, 3).map(row => row.value!.toFixed(2))).toEqual(['10.01', '8.03', '9.61'])
  })
})

describe('the recorded summary', () => {
  const { estimate, values } = recorded.summary
  it('takes another station on some days, which is what it is there to show', () => {
    expect(new Set(liveData(estimate, values).estimates.flatMap(row => row.taken)).size).toBeGreaterThan(1)
  })
})
