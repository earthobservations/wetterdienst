import { execFileSync } from 'node:child_process'
import { readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { bibtexEscape, bibtexKey, bibtexOf, bibtexUrl } from '../../app/utils/data-citation'
import { cliOf, curlOf, LIBRARY_OPTION_DEFAULTS, libraryParamsOf, paramsOf, pythonString, pythonValue, shellQuote, snippetsOf, urlOf } from '../../app/utils/data-request'
import { REQUEST_CLASSES } from '../../app/utils/request-classes'
import { CASES, ORIGIN } from '../helpers/data-request-cases'

// "Get this data" (GH-4801). The snippets of every case are written to `tests/fixtures/data-request-snippets.json`, which
// `tests/ui/test_app_get_this_data.py` holds to the library (its signatures, its options) and to the command line (its options), and which this
// test holds to what the code writes: after an intended change, `UPDATE_SNIPPETS=1 pnpm vitest run tests/unit/data-request.test.ts` writes it again.
// Here the link is held to the OpenAPI snapshot of the backend, and the escapes to a real shell.

const SNIPPETS = fileURLToPath(new URL('../fixtures/data-request-snippets.json', import.meta.url))
const OPENAPI = fileURLToPath(new URL('../../../tests/ui/openapi.snapshot.json', import.meta.url))

// beside the cases, what the library's test holds to the library: the defaults the snippets leave out, and the request class of each network
function written() {
  return {
    ...Object.fromEntries(CASES.map(({ name, request }) => [name, { operation: request.operation, query: request.query, ...snippetsOf(request, ORIGIN) }])),
    _library: { option_defaults: LIBRARY_OPTION_DEFAULTS, request_classes: REQUEST_CLASSES },
  }
}

describe('the snippets file', () => {
  it('is what the code writes for every case (UPDATE_SNIPPETS=1 writes it again)', () => {
    if (process.env.UPDATE_SNIPPETS === '1')
      writeFileSync(SNIPPETS, `${JSON.stringify(written(), null, 2)}\n`)
    expect(JSON.parse(readFileSync(SNIPPETS, 'utf8'))).toEqual(JSON.parse(JSON.stringify(written())))
  })

  it('has the library\'s tables beside the cases', () => {
    const { _library: library } = JSON.parse(readFileSync(SNIPPETS, 'utf8'))
    expect(Object.keys(library.request_classes).length).toBeGreaterThan(25)
    expect(library.request_classes['dwd/observation']).toBe('wetterdienst.provider.dwd.observation.DwdObservationRequest')
  })

  it('has a case for every operation', () => {
    expect(new Set(CASES.map(({ request }) => request.operation))).toEqual(new Set(['values', 'interpolate', 'summarize', 'history', 'kostra']))
  })
})

// ---- the link against the OpenAPI snapshot ------------------------------------------------------------------------------------------------------------------

interface Schema { type?: string, enum?: unknown[], anyOf?: Schema[], items?: Schema, minimum?: number, maximum?: number, exclusiveMinimum?: number, exclusiveMaximum?: number }
interface Parameter { name: string, in: string, required?: boolean, schema: Schema }

/** Whether a query value, which is text, is one the schema of the parameter takes */
function takes(schema: Schema, text: string): boolean {
  if (schema.anyOf)
    return schema.anyOf.some(option => option.type === 'null' ? false : takes(option, text))
  if (schema.enum)
    return schema.enum.map(String).includes(text)
  switch (schema.type) {
    case 'boolean': return text === 'true' || text === 'false'
    case 'integer':
    case 'number': {
      const number = Number(text)
      if (text.trim() === '' || !Number.isFinite(number) || (schema.type === 'integer' && !Number.isInteger(number)))
        return false
      return (schema.minimum === undefined || number >= schema.minimum) && (schema.maximum === undefined || number <= schema.maximum)
        && (schema.exclusiveMinimum === undefined || number > schema.exclusiveMinimum) && (schema.exclusiveMaximum === undefined || number < schema.exclusiveMaximum)
    }
    case 'array': return text.split(',').every(part => part !== '' && takes(schema.items ?? {}, part))
    case 'object': {
      try {
        const parsed: unknown = JSON.parse(text)
        return typeof parsed === 'object' && parsed !== null && !Array.isArray(parsed)
      }
      catch { return false }
    }
    default: return true
  }
}

describe('the link, against the OpenAPI snapshot of the backend', () => {
  const openapi = JSON.parse(readFileSync(OPENAPI, 'utf8')) as { paths: Record<string, { get?: { parameters: Parameter[] } }> }

  for (const { name, request } of CASES) {
    it(`${name}: is a path of the API with the parameters it has, whose values they take`, () => {
      const url = new URL(urlOf(request, ORIGIN))
      expect(url.origin).toBe(ORIGIN)
      const operation = openapi.paths[url.pathname]?.get
      expect(operation, `${url.pathname} is no path of the API`).toBeDefined()
      const declared = new Map(operation!.parameters.filter(parameter => parameter.in === 'query').map(parameter => [parameter.name, parameter]))
      const asked = [...url.searchParams.entries()]
      for (const [key, value] of asked) {
        const parameter = declared.get(key)
        expect(parameter, `${key} is no parameter of ${url.pathname}`).toBeDefined()
        expect(takes(parameter!.schema, value), `${key}=${value} is not what ${url.pathname} takes`).toBe(true)
      }
      for (const parameter of declared.values()) {
        if (parameter.required)
          expect(asked.map(([key]) => key), `${parameter.name} is required`).toContain(parameter.name)
      }
      // the path is the stable one of the contract
      expect(url.pathname.startsWith('/api/v1/')).toBe(true)
    })

    it(`${name}: is the query of the page, read back`, () => {
      const url = new URL(urlOf(request, ORIGIN))
      expect([...url.searchParams.entries()]).toEqual(paramsOf(request).map(({ key, text }) => [key, text]))
    })
  }

  it('leaves out what is the page\'s own (`with_metadata`) and what holds nothing', () => {
    const url = new URL(urlOf({ operation: 'values', query: { provider: 'dwd', network: 'observation', parameters: 'daily/kl', with_metadata: true, stations: '', timestamp: undefined, shape: null } }, ORIGIN))
    expect([...url.searchParams.keys()]).toEqual(['provider', 'network', 'parameters'])
  })

  it('refuses a key it has no snippet for, so that none is silently left out of Python and the command', () => {
    expect(() => snippetsOf({ operation: 'values', query: { provider: 'dwd', network: 'observation', parameters: 'daily/kl', plausibility: 'soft' } }, ORIGIN)).toThrow(/plausibility/)
  })

  it('reads well: the commas and slashes of a list are left as they are', () => {
    expect(urlOf({ operation: 'values', query: { provider: 'dwd', network: 'observation', parameters: 'daily/kl,daily/more_precip', timestamp: '2020-01-01/2020-01-31' } }, 'https://x.test/'))
      .toBe('https://x.test/api/v1/values?provider=dwd&network=observation&parameters=daily/kl,daily/more_precip&timestamp=2020-01-01/2020-01-31')
  })
})

// ---- the escapes against a real shell ---------------------------------------------------------------------------------------------------------------------

/** The arguments a POSIX shell hands to a command that the snippet's text names: the real shell reads the text, a function stands in for the command */
function shellArguments(snippet: string, command: string): string[] {
  const out = execFileSync('sh', ['-c', `${command}() { printf '%s\\0' "$@"; }\n${snippet}`], { encoding: 'utf8' })
  return out.split('\0').slice(0, -1)
}

describe('what a shell reads', () => {
  const HOSTILE = ['plain', 'with space', 'it\'s', 'a"b', '$(echo pwned)', '`echo pwned`', '$HOME', 'a\\b', 'line\nbreak', 'ünï ö', '', '--option', '*', 'a;b|c&d>e', '#hash', '~']

  it('gets back every word as it was written, in quotes where it needs them', () => {
    for (const word of HOSTILE)
      expect(shellArguments(`x ${shellQuote(word)}`, 'x'), JSON.stringify(word)).toEqual([word])
  })

  it('leaves a plain word as it is', () => {
    expect(shellQuote('daily/climate_summary,x')).toBe('daily/climate_summary,x')
    expect(shellQuote('it\'s')).toBe('\'it\'\\\'\'s\'')
  })

  for (const { name, request } of CASES) {
    it(`${name}: curl and the command get the arguments of the query`, () => {
      const expected = paramsOf(request)
      expect(shellArguments(curlOf(request, ORIGIN), 'curl')).toEqual(['--get', urlOf({ ...request, query: {} }, ORIGIN), ...expected.flatMap(({ key, text }) => ['--data-urlencode', `${key}=${text}`])])
      // the page sends every option; the command has those that are not the library's own (the units: only the types that differ)
      const library = libraryParamsOf(request)
      expect(shellArguments(cliOf(request), 'wetterdienst')).toEqual([request.operation, ...library.map(({ key, text }) => `--${key.replace(/_/g, '-')}=${text}`)])
      expect(library.length).toBeLessThanOrEqual(expected.length)
    })
  }
})

describe('what Python reads', () => {
  it('writes a string as a literal with its escapes', () => {
    expect(pythonString('a"b\\c\nd ü')).toBe('"a\\"b\\\\c\\nd ü"')
  })

  it('writes JSON as Python: true, null, a dict, a list', () => {
    expect(pythonValue({ a: true, b: null, c: [1, 2.5, 'x'], d: { e: false } })).toBe('{"a": True, "b": None, "c": [1, 2.5, "x"], "d": {"e": False}}')
  })
})

describe('the extras of the library', () => {
  it('are named for an interpolation, for the road weather of DWD, and for both', async () => {
    const { installOf } = await import('../../app/utils/data-request')
    const query = { provider: 'dwd', network: 'observation', parameters: 'daily/kl' }
    expect(installOf({ operation: 'values', query })).toBe('pip install wetterdienst')
    expect(installOf({ operation: 'interpolate', query })).toBe('pip install "wetterdienst[interpolation]"')
    expect(installOf({ operation: 'values', query: { ...query, network: 'road' } })).toBe('pip install "wetterdienst[bufr]"')
    expect(installOf({ operation: 'interpolate', query: { ...query, network: 'road' } })).toBe('pip install "wetterdienst[interpolation,bufr]"')
    expect(installOf({ operation: 'kostra', query: { latitude: 50, longitude: 10 } })).toBe('pip install wetterdienst')
  })
})

describe('the Python of the case', () => {
  const python = (name: string) => snippetsOf(CASES.find(entry => entry.name === name)!.request, ORIGIN).python

  it('imports the request class of the network, as the README does, and asks for the stations by id', () => {
    expect(python('explorer-values')).toBe([
      'from wetterdienst.provider.dwd.observation import DwdObservationRequest',
      '',
      'request = DwdObservationRequest(',
      '    parameters=[("daily", "climate_summary", "temperature_air_mean_2m"), ("daily", "climate_summary", "precipitation_amount")],',
      '    start="2020-01-01",',
      '    end="2020-01-31",',
      ')',
      'stations = request.filter_by_station_id(station_id=("00011", "05779"))',
      'result = stations.values().all()',
      'print(result.df)',
    ].join('\n'))
  })

  it('names the options that are not the library\'s own, and imports `Options` only then', () => {
    const changed = python('explorer-values-a-day-and-no-names')
    expect(changed).toContain('from wetterdienst import Options\nfrom wetterdienst.provider.dwd.observation import DwdObservationRequest\n')
    expect(changed).toContain('    options=Options(\n        humanize=False,\n        convert_units=False,\n        unit_targets={"temperature": "degree_fahrenheit", "speed": "knots"},\n        shape="wide",\n        skip_empty=True,\n        skip_threshold=0.5,\n        skip_criteria="mean",\n        drop_nulls=False,\n    ),')
    expect(python('explorer-values')).not.toContain('Options')
    // the command leaves out the same: a plain request has no option beside the request's own
    expect(cliOf(CASES.find(entry => entry.name === 'explorer-values')!.request)).toBe('wetterdienst values \\\n  --provider=dwd \\\n  --network=observation \\\n  --parameters=daily/climate_summary/temperature_air_mean_2m,daily/climate_summary/precipitation_amount \\\n  --timestamp=2020-01-01/2020-01-31 \\\n  --stations=00011,05779')
  })

  it('has every option of an estimate that the reader changed, and none that is the library\'s own', () => {
    const interpolate = python('explorer-interpolate-all-changed')
    for (const line of ['geo_use_nearby_station_distance=2', 'geo_station_distance={"precipitation_amount": 12}', 'geo_station_distance_homogeneous=55', 'geo_station_distance_heterogeneous=25', 'geo_min_gain_of_value_pairs=0.2', 'geo_num_additional_stations=5'])
      expect(interpolate).toContain(line)
    const summarize = python('explorer-summarize-all-changed')
    for (const line of ['geo_station_distance={"precipitation_amount": 12}', 'geo_station_distance_homogeneous=55', 'geo_station_distance_heterogeneous=25', 'geo_min_gain_of_value_pairs=0.2', 'geo_num_additional_stations=5'])
      expect(summarize).toContain(line)
    expect(summarize).not.toContain('geo_use_nearby_station_distance')
    // the command names the same, by its flags
    const command = cliOf(CASES.find(entry => entry.name === 'explorer-summarize-all-changed')!.request)
    for (const flag of ['--summary-station-distance=', '--summary-station-distance-homogeneous=55', '--summary-station-distance-heterogeneous=25', '--min-gain-of-value-pairs=0.2', '--num-additional-stations=5'])
      expect(command).toContain(flag)
    // a plain estimate has none of them
    expect(python('explorer-summarize')).not.toContain('Options')
  })

  it('resolves by name a network it has no class for', () => {
    expect(snippetsOf({ operation: 'values', query: { provider: 'newprovider', network: 'observation', parameters: 'daily/kl', stations: '1' } }, ORIGIN).python)
      .toContain('from wetterdienst import Wetterdienst\n\nrequest = Wetterdienst.resolve("newprovider", "observation")(')
  })

  it('names the units that are not the library\'s own, and none where all of them are', () => {
    expect(python('explorer-values')).not.toContain('unit_targets')
    expect(python('explorer-values-a-day-and-no-names')).toContain('unit_targets={"temperature": "degree_fahrenheit", "speed": "knots"}')
    expect(cliOf(CASES.find(entry => entry.name === 'explorer-values')!.request)).not.toContain('unit-targets')
    // the page's own link and curl carry all of them
    expect(snippetsOf(CASES.find(entry => entry.name === 'explorer-values')!.request, ORIGIN).curl).toContain('unit_targets=')
  })

  it('takes a day or a month as the whole of it, and an estimate for a point', () => {
    expect(python('explorer-values-a-day-and-no-names')).toContain('start="2020-05",\n    end="2020-05",')
    expect(python('explorer-interpolate')).toContain('interpolated = request.interpolate(latlon=(50.79, 13.79), elevation=700)')
    expect(python('explorer-interpolate')).toContain('geo_station_distance={"precipitation_amount": 10}')
    expect(python('explorer-summarize')).toContain('summarized = request.summarize(latlon=(53.55, 9.99))')
  })

  it('reads the history by station and the design rainfall by point', () => {
    expect(python('history')).toContain('print(history.to_json(sections={"geography", "name"}))')
    expect(python('kostra')).toBe('from wetterdienst.provider.dwd.kostra import DwdKostraRequest\n\nrequest = DwdKostraRequest(latitude=50.7313, longitude=13.7516)\nprint(request.query().to_dict())')
  })
})

// ---- the citation -----------------------------------------------------------------------------------------------------------------------------------------

/** A BibTeX entry read the way BibTeX reads it: a type and a key, then `name = {value}` fields with balanced braces, the value verbatim (no TeX is run) */
function parseBibtex(entry: string): { type: string, key: string, fields: Record<string, string> } {
  const head = /^@(\w+)\{([^,\s]+),/.exec(entry)
  if (!head)
    throw new Error('no entry')
  const fields: Record<string, string> = {}
  let at = head[0].length
  while (at < entry.length) {
    const name = /\s*(\w+)\s*=\s*\{/y
    name.lastIndex = at
    const found = name.exec(entry)
    if (!found)
      break
    let depth = 1
    let end = name.lastIndex
    while (depth > 0 && end < entry.length) {
      if (entry[end] === '\\') {
        end += 2
        continue
      }
      depth += entry[end] === '{' ? 1 : entry[end] === '}' ? -1 : 0
      end++
    }
    if (depth !== 0)
      throw new Error(`the braces of ${found[1]} are not balanced`)
    fields[found[1]!] = entry.slice(name.lastIndex, end - 1)
    at = end
    const comma = /\s*,/y
    comma.lastIndex = at
    if (comma.test(entry))
      at = comma.lastIndex
  }
  return { type: head[1]!, key: head[2]!, fields }
}

/** What TeX makes of the escapes of a text, the way `bibtexEscape` wrote them */
const TEX_UNESCAPES: Record<string, string> = { 'textbackslash{}': '\\', 'textasciitilde{}': '~', 'textasciicircum{}': '^' }
const unescapeTex = (text: string) => text.replace(/\\(textbackslash\{\}|textasciitilde\{\}|textasciicircum\{\}|[{}&%$#_])/g, (_, escaped: string) => TEX_UNESCAPES[escaped] ?? escaped)

describe('the BibTeX', () => {
  it('is an entry that BibTeX reads: balanced braces, the address as it was and the texts as they were, for every case', () => {
    for (const { name, request } of CASES) {
      const url = urlOf(request, ORIGIN)
      const title = `daily/climate_summary: temperature_air_mean_2m, ${name} 100% {x} & #1`
      const entry = bibtexOf({ author: 'Météo & Co_Ltd', title, version: '0.160.0', retrieved: '2026-12-17', url, licence: { name: 'CC BY 4.0', url: 'https://creativecommons.org/licenses/by/4.0/' }, credit: 'Source: Météo' })
      const parsed = parseBibtex(entry)
      expect(parsed.type).toBe('misc')
      // verbatim: what `\\url{}` and biblatex read is the address of the request, with no backslash in it
      expect(parsed.fields.url, name).toBe(bibtexUrl(url))
      expect(parsed.fields.url).not.toContain('\\')
      expect(new URL(parsed.fields.url!).searchParams.toString()).toBe(new URL(url).searchParams.toString())
      expect(unescapeTex(parsed.fields.title!)).toBe(title)
      expect(unescapeTex(parsed.fields.author!.slice(1, -1))).toBe('Météo & Co_Ltd')
      expect(parsed.fields.year).toBe('2026')
    }
  })

  it('escapes what TeX reads as commands, and writes an address as a style sets it', () => {
    expect(bibtexEscape('temperature_air_mean_2m & 5% #1 $ {x} ~ ^ \\')).toBe('temperature\\_air\\_mean\\_2m \\& 5\\% \\#1 \\$ \\{x\\} \\textasciitilde{} \\textasciicircum{} \\textbackslash{}')
    // the address is verbatim in the field: `&`, `%` and `#` are not escaped, what a braced field cannot hold is percent-encoded
    expect(bibtexUrl('https://x.test/api/v1/values?a=1&b=%2C#c')).toBe('https://x.test/api/v1/values?a=1&b=%2C#c')
    expect(bibtexUrl('https://x.test/a{b}c\\d e"f')).toBe('https://x.test/a%7Bb%7Dc%5Cd%20e%22f')
  })

  it('is an entry of the provider, the data, the version, the day, the address and the licence', () => {
    const entry = bibtexOf({
      author: 'Deutscher Wetterdienst',
      title: 'daily/climate_summary: temperature_air_mean_2m, 00011 Donaueschingen',
      version: '0.160.0',
      retrieved: '2026-12-17',
      url: 'https://wetterdienst.example.org/api/v1/values?provider=dwd&network=observation',
      licence: { name: 'CC BY 4.0', url: 'https://creativecommons.org/licenses/by/4.0/' },
      credit: 'Source: Deutscher Wetterdienst',
    })
    expect(entry).toBe([
      '@misc{deutscher_wetterdienst_daily_climate_summary_2026_92d488,',
      '  author = {{Deutscher Wetterdienst}},',
      '  title = {daily/climate\\_summary: temperature\\_air\\_mean\\_2m, 00011 Donaueschingen},',
      '  howpublished = {Retrieved with wetterdienst 0.160.0},',
      '  year = {2026},',
      '  urldate = {2026-12-17},',
      '  url = {https://wetterdienst.example.org/api/v1/values?provider=dwd&network=observation},',
      '  note = {Source: Deutscher Wetterdienst. Licence: CC BY 4.0, https://creativecommons.org/licenses/by/4.0/}',
      '}',
    ].join('\n'))
  })

  it('has a key that is one word of letters, whichever the provider is called, and none of two requests share', () => {
    expect(bibtexKey('Météo-France', 'hourly/observation: temperature', '2026-12-17', 'https://x.test/a')).toMatch(/^meteo_france_hourly_observation_2026_[0-9a-f]{6}$/)
    expect(bibtexKey('National Oceanic and Atmospheric Administration', 'daily/data: x', '2026-12-17', 'https://x.test/a')).toMatch(/^national_oceanic_and_daily_data_2026_/)
    expect(bibtexKey('Český hydrometeorologický ústav', 'daily/data: x', '2026-12-17', 'u')).toMatch(/^cesky_hydrometeorologicky_ustav_daily_data_2026_/)
    expect(bibtexKey('DWD', 'daily/kl', '2026-12-17', 'https://x.test/?stations=00011')).not.toBe(bibtexKey('DWD', 'daily/kl', '2026-12-17', 'https://x.test/?stations=00044'))
  })

  it('says that the values were calculated, for an estimate', () => {
    const entry = bibtexOf({ author: 'Deutscher Wetterdienst', title: 'daily/kl', version: '0.160.0', retrieved: '2026-12-17', url: 'https://x.test/api/v1/interpolate', licence: null, credit: 'Source: Deutscher Wetterdienst', estimate: 'interpolate' })
    expect(entry).toContain('note = {Source: Deutscher Wetterdienst. Values selected or calculated by wetterdienst from the stations around the point, not measured at the point}')
    // a credit line that ends in a full stop is not followed by a second
    expect(bibtexOf({ author: 'ECCC', title: 'x', version: null, retrieved: '2026-12-17', url: 'https://x.test/', licence: { name: 'OGL', url: 'https://x.test/l' }, credit: 'Environment and Climate Change Canada.' })).toContain('note = {Environment and Climate Change Canada. Licence: OGL, https://x.test/l}')
  })

  it('has no author and no version where it does not know them', () => {
    const entry = bibtexOf({ author: null, title: 'x', version: null, retrieved: '2026-01-02', url: 'https://x.test/', licence: null, credit: null })
    expect(entry).not.toContain('author')
    expect(entry).toContain('howpublished = {Retrieved with wetterdienst}')
    expect(entry).not.toContain('note')
  })
})
