import type { ExampleValues } from '../../app/utils/api-examples'
import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { API_EXAMPLES, EXAMPLE_POINTS, EXAMPLE_STATIONS, WARNING_LANGUAGES } from '../../app/utils/api-examples'
import { mcpOf, paramsOf, snippetsOf } from '../../app/utils/data-request'
import en from '../../i18n/locales/en.json'

// The examples of the API page (GH-5368). Here each is held to the OpenAPI snapshot of the backend and its answer is read from a
// recorded one; what it writes for REST, Python, the command line and MCP is written to `tests/fixtures/api-example-snippets.json`,
// which `tests/ui/test_app_api_examples.py` holds to the library, the command line and the tools of the MCP server.

const SNIPPETS = fileURLToPath(new URL('../fixtures/api-example-snippets.json', import.meta.url))
const OPENAPI = fileURLToPath(new URL('../../../tests/ui/openapi.snapshot.json', import.meta.url))
const ORIGIN = 'https://wetterdienst.example.org'
const VALUES: ExampleValues = { station: '01975', point: '53.55,9.99', day: '2026-01-15', recent: '2025-12-16/2026-01-15', firstYear: 2016, lastYear: 2025, wmo: '10381', language: 'de' }
const requests = () => API_EXAMPLES.map(example => ({ example, request: example.request(VALUES) }))

function written() {
  return Object.fromEntries(requests().map(({ example, request }) => [
    example.id,
    { operation: request.operation, query: Object.fromEntries(paramsOf(request).map(({ key, text }) => [key, text])), ...snippetsOf(request, ORIGIN), mcp: mcpOf(request) },
  ]))
}

interface Schema { type?: string, enum?: unknown[], anyOf?: Schema[] }
interface Parameter { name: string, in: string, required?: boolean, schema: Schema }

function takes(schema: Schema, text: string): boolean {
  if (schema.anyOf)
    return schema.anyOf.some(option => option.type !== 'null' && takes(option, text))
  if (schema.enum)
    return schema.enum.map(String).includes(text)
  if (schema.type === 'boolean')
    return text === 'true' || text === 'false'
  if (schema.type === 'integer' || schema.type === 'number')
    return text !== '' && Number.isFinite(Number(text))
  return true
}

const openapi = JSON.parse(readFileSync(OPENAPI, 'utf8')) as { paths: Record<string, { get?: { parameters: Parameter[] } }> }

describe('the examples of the API page', () => {
  it('write what the snippets file holds (UPDATE_SNIPPETS=1 writes it again)', () => {
    if (process.env.UPDATE_SNIPPETS === '1')
      writeFileSync(SNIPPETS, `${JSON.stringify(written(), null, 2)}\n`)
    expect(JSON.parse(readFileSync(SNIPPETS, 'utf8'))).toEqual(written())
  })

  for (const { example, request } of requests()) {
    it(`${example.id}: asks a path of the API for parameters it has, with values they take`, () => {
      const url = new URL(snippetsOf(request, ORIGIN).url)
      const operation = openapi.paths[url.pathname]?.get
      expect(operation, url.pathname).toBeDefined()
      const declared = new Map(operation!.parameters.filter(parameter => parameter.in === 'query').map(parameter => [parameter.name, parameter]))
      for (const [key, value] of url.searchParams) {
        expect(declared.get(key), key).toBeDefined()
        expect(takes(declared.get(key)!.schema, value), `${key}=${value}`).toBe(true)
      }
      for (const parameter of declared.values()) {
        if (parameter.required)
          expect([...url.searchParams.keys()]).toContain(parameter.name)
      }
    })

    it(`${example.id}: has its words and explains every part of its request`, () => {
      expect(Object.keys((en.api.examples as unknown as Record<string, object>)[example.id] ?? {})).toEqual(['title', 'text', 'empty'])
      for (const { key } of paramsOf(request))
        expect(Object.keys(en.api.params), key).toContain(key)
    })
  }

  it('offers stations and places with a name, and the warnings in a language DWD writes', () => {
    expect(EXAMPLE_STATIONS.every(({ value, label }) => /^\d{5}$/.test(value) && label)).toBe(true)
    expect(EXAMPLE_POINTS.every(({ value, label }) => /^\d+\.\d+,\d+\.\d+$/.test(value) && label)).toBe(true)
    const language = openapi.paths['/api/v1/alerts']!.get!.parameters.find(parameter => parameter.name === 'language')!
    expect(WARNING_LANGUAGES.filter(value => !takes(language.schema, value))).toEqual([])
  })
})

describe('the answers of the examples', () => {
  const words = { t: (key: string) => key.replace('api.examples.', ''), name: (parameter: string) => parameter }
  const read = (id: string, body: unknown) => API_EXAMPLES.find(example => example.id === id)!.answer(body, words)
  const metadata = { parameters: [{ name: 'temperature_air_max_2m', unit_symbol: '°C' }, { name: 'precipitation_amount', unit_symbol: 'mm' }] }

  it('names the unit the answer gives in the table head, and one row per day', () => {
    const answer = read('yesterday', {
      metadata,
      values: [
        { timestamp: '2026-01-15T00:00:00+00:00', parameter: 'temperature_air_max_2m', value: 4.2 },
        { timestamp: '2026-01-15T00:00:00+00:00', parameter: 'precipitation_amount', value: null },
      ],
    })
    expect(answer.columns).toEqual(['date', 'temperature_air_max_2m, °C', 'precipitation_amount, mm'])
    expect(answer.rows).toEqual([['2026-01-15', 4.2, null]])
  })

  it('marks a year that is not complete, in the table and the chart', () => {
    const answer = read('frost', { series: [{ groups: [{ year: 2024, count: 40, complete: true }, { year: 2025, count: 12, complete: false }] }] })
    expect(answer.rows).toEqual([['2024', 40], ['2025 *', 12]])
    expect(answer.chart).toEqual({ labels: ['2024', '2025 *'], values: [40, 12], unit: 'days', marked: [false, true] })
    expect(answer.note).toBe('incomplete')
    expect(read('frost', { series: [{ groups: [{ year: 2024, count: 40, complete: true }] }] }).note).toBeUndefined()
  })

  it('reads who has run a station out of the section of the names', () => {
    const operator = [{ operator_name: 'DWD', valid_from: '1952-11-11T00:00:00+00:00', valid_to: null }]
    expect(read('history', { histories: [{ name: { station: [], operator } }] }).rows).toEqual([['DWD', '1952-11-11', null]])
  })

  it('names the level of a warning as the app does, and a preliminary information as no warning', () => {
    const alert = { event: 'WINDBÖEN', onset: null, expires: null }
    const answer = read('warnings', { alerts: [{ ...alert, severity: 'Minor' }, { ...alert, severity: 'Severe', urgency: 'Future' }, { ...alert, severity: 'Other' }] })
    expect(answer.rows.map(row => row[1])).toEqual(['warnings.level.1', 'warnings.level.preliminary', 'warnings.level.unknown'])
  })

  it('says how severe a storm cell is in the words of its scale, not as a warning level', () => {
    const cells = [{ cell_id: '1', severity: 2, severity_label: 'severe', distance: 12.34 }, { cell_id: '2', severity: null, severity_label: null, distance: 1 }]
    expect(read('storms', { cells }).rows).toEqual([['1', 'radar.cellsSeverityLabel.severe', 12.3], ['2', 'radar.cellsSeverityUnknown', 1]])
  })

  it('gives no row for a value that is none, so that an answer of them reads as empty', () => {
    const row = { timestamp: '2026-01-15T00:00:00+00:00', parameter: 'temperature_air_mean_2m', value: null, taken_station_ids: [], taken_station_id: null, distance: null }
    for (const id of ['yesterday', 'between', 'summary'])
      expect(read(id, { values: [row] }).rows, id).toEqual([])
  })

  it('reads an answer with nothing in it as no rows', () => {
    const empty = { metadata, values: [], stations: [], alerts: [], cells: [], series: [], histories: [] }
    for (const example of API_EXAMPLES)
      expect(example.answer(empty, words).rows, example.id).toEqual([])
  })
})
