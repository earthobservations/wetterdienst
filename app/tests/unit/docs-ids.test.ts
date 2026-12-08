import { describe, expect, it } from 'vitest'
import { aliasesOf, headingsOf, sphinxId } from '../../modules/docs/ids'

// The ids of the headings of a page: the ones MDC renders (the parser the pages are rendered by is the one that is asked), and the ones
// Sphinx gave, which a link out there names (GH-3419).

describe('headingsOf', () => {
  it('gives the ids the page renders: a leading digit gets an underscore, runs of dashes fold, emphasis and code are their text', async () => {
    const headings = await headingsOf([
      '## 10_minutes',
      '## The daily -1 and the weekly reader',
      '## `wetterdienst.x.__init__`',
      '## wetterdienst.x.__init__',
      '## Migrating from 0.139.0',
      '## Station ids (a WMO, WIGOS or ICAO id)',
      '## `wind_speed_mean` and **bold**',
    ].join('\n\n'))
    expect(headings.map(heading => [heading.id, heading.text])).toEqual([
      ['_10_minutes', '10_minutes'],
      ['the-daily-1-and-the-weekly-reader', 'The daily -1 and the weekly reader'],
      ['wetterdienstx__init__', 'wetterdienst.x.__init__'],
      ['wetterdienstxinit', 'wetterdienst.x.init'],
      ['migrating-from-01390', 'Migrating from 0.139.0'],
      ['station-ids-a-wmo-wigos-or-icao-id', 'Station ids (a WMO, WIGOS or ICAO id)'],
      ['wind_speed_mean-and-bold', 'wind_speed_mean and bold'],
    ])
  })

  it('numbers a heading that repeats, and leaves out what is in a code block', async () => {
    const headings = await headingsOf('# A\n\n## Same\n\n```bash\n# a comment\n```\n\n## Same\n\n### Same\n')
    expect(headings.map(heading => heading.id)).toEqual(['a', 'same', 'same-1', 'same-2'])
  })
})

describe('sphinxId', () => {
  it.each([
    ['Migrating from 0.139.0', 'migrating-from-0-139-0'],
    ['10_minutes', 'minutes'],
    ['Wasserstra\u00DFen', 'wasserstraszen'],
    ['Station ids (a WMO, WIGOS or ICAO id)', 'station-ids-a-wmo-wigos-or-icao-id'],
    ['  M\u00E9t\u00E9o-France  ', 'meteo-france'],
    ['wind_speed_mean', 'wind-speed-mean'],
    ['1 minute', 'minute'],
    ['---', ''],
  ])('makes %j of %j', (title, id) => {
    expect(sphinxId(title)).toBe(id)
  })
})

describe('aliasesOf', () => {
  const headings = [
    { id: '_10_minutes', text: '10_minutes', depth: 2 },
    { id: 'metadata', text: 'metadata', depth: 2 },
    { id: 'metadata-1', text: 'metadata', depth: 3 },
    { id: 'migrating-from-01390', text: 'Migrating from 0.139.0', depth: 1 },
    { id: 'wind_speed_mean', text: 'wind_speed_mean', depth: 3 },
  ]

  it('names the Sphinx id of each heading that the page does not have, for the first of a repeated one', () => {
    expect(aliasesOf(headings)).toEqual({
      'minutes': '_10_minutes',
      'migrating-from-0-139-0': 'migrating-from-01390',
      'wind-speed-mean': 'wind_speed_mean',
    })
  })

  it('gives each entry of the glossary the term id Sphinx gave it', () => {
    expect(aliasesOf(headings, new Set(['wind_speed_mean']))).toMatchObject({ 'term-wind_speed_mean': 'wind_speed_mean' })
  })
})
