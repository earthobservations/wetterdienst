import { afterEach, describe, expect, it, vi } from 'vitest'
import { DOCS_PAGE_KIND, DOCS_SECTION_KIND, docsIndex, forgetDocsIndex, isSearchIndex, rankDocs, rankOfDocs, searchDocs, stemOf } from '../../app/utils/docs-search'
import { buildIndex, wordCount } from '../../app/utils/search-index'
import { parseBody } from '../../modules/docs/ids'
import { searchDocs as docsOf, qualifiedTitles, sectionsIn } from '../../modules/docs/search'

// The search of the documentation (GH-3419): the sections the build reads from a page, the titles that tell pages apart, and how the hits are ranked.
// `docs-cutover.test.ts` holds the ranking to the real pages.

describe('the sections of a page', () => {
  it('are its `##` and `###` headings with the ids the page gives them and the words under each, and the text before the first heading', async () => {
    const body = await parseBody([
      'The page starts here, with `code` in it.',
      '',
      '## First',
      '',
      'Words of the first section.',
      '',
      '### Same',
      '',
      '| a | b |',
      '| - | - |',
      '| one | two |',
      '',
      '```bash',
      'wetterdienst values',
      '```',
      '',
      '## Same',
      '',
      '#### Deeper',
      '',
      'Belongs to the one above.',
    ].join('\n'))
    const { lead, sections } = sectionsIn(body)
    expect(lead).toBe('The page starts here, with code in it.')
    expect(sections.map(section => [section.id, section.depth, section.heading])).toEqual([['first', 2, 'First'], ['same', 3, 'Same'], ['same-1', 2, 'Same']])
    expect(sections[0]!.text).toBe('Words of the first section.')
    // a table and a code block are words as well, a cell apart from the next
    expect(sections[1]!.text).toContain('one two')
    expect(sections[1]!.text).toContain('wetterdienst values')
    expect(sections[2]!.text).toBe('Deeper Belongs to the one above.')
  })

  it('reads the headings in a part of the page, and every variant of an example however long the text before it', async () => {
    const body = await parseBody([
      '::div{.docs-example}',
      '',
      '## Example',
      '',
      'word '.repeat(150),
      '',
      ':::docs-tabs{tabs="python rest" block="1"}',
      '::::docs-tab{name="python"}',
      '**Python**',
      '',
      '```python',
      'request = 1',
      '```',
      '::::',
      '::::docs-tab{name="rest"}',
      '**REST**',
      '',
      '```bash',
      'curl address',
      '```',
      '::::',
      ':::',
      '::',
    ].join('\n'))
    const { sections } = sectionsIn(body)
    expect(sections.map(section => section.id)).toEqual(['example'])
    expect(sections[0]!.text).toContain('Python request = 1')
    expect(sections[0]!.text).toContain('REST curl address')
  })

  it('keeps the two paragraphs of a list item apart, which the parser joins with a break', async () => {
    const body = await parseBody('## List\n\n- name · required\n\n  The description.\n')
    expect(sectionsIn(body).sections[0]!.text).toBe('name · required The description.')
  })

  it('are found inside a fold as well', async () => {
    const body = await parseBody('## Questions\n\n<details>\n<summary>Units</summary>\n\n### Does it convert units?\n\nIt does.\n\n</details>\n')
    const { sections } = sectionsIn(body)
    expect(sections.map(section => [section.heading, section.text])).toEqual([['Questions', 'Units'], ['Does it convert units?', 'It does.']])
  })

  it('are found as the title of a fold', async () => {
    const body = await parseBody('## Details\n\n<details>\n<summary>\n\n### Places\n\n</summary>\n\nA point by name.\n\n</details>\n')
    expect(sectionsIn(body).sections.map(section => [section.id, section.text])).toEqual([['details', ''], ['places', 'A point by name.']])
  })

  it('stop at 600 characters of text', async () => {
    const body = await parseBody(`## Long\n\n${Array.from({ length: 80 }, (_, at) => `Paragraph ${at} of some words.`).join('\n\n')}\n`)
    expect(sectionsIn(body).sections[0]!.text.length).toBeLessThanOrEqual(600)
  })

  it('keep the issues that are cited after those characters, each once', async () => {
    const body = await parseBody(`## Long\n\nFirst (GH-1).\n\n${'word '.repeat(150)}\n\nLater (GH-22).\n\nLast (GH-1, GH-22).\n`)
    const { text } = sectionsIn(body).sections[0]!
    expect(text.match(/GH-\d+/g)).toEqual(['GH-1', 'GH-22'])
    expect(text).not.toContain('Later')
  })
})

describe('the entries of the index', () => {
  const pages = [
    { route: '/docs/usage/station_ids', title: 'Find a station by WMO, WIGOS or ICAO id', description: 'One id.', lead: 'lead', sections: [{ id: 'the-compact-text', depth: 2 as const, heading: 'The compact text', text: 'Words.' }] },
  ]

  it('are a page and its sections, a section at the id of its heading, the page known by its file name as well', () => {
    const docs = docsOf(pages)
    expect(docs.map(doc => [doc.kind, doc.title, doc.to])).toEqual([
      [DOCS_PAGE_KIND, 'Find a station by WMO, WIGOS or ICAO id', '/docs/usage/station_ids'],
      [DOCS_SECTION_KIND, 'The compact text', '/docs/usage/station_ids#the-compact-text'],
    ])
    expect(docs[0]!.alias).toBe('station ids')
  })

  it('find a page by its file name, and a section by its heading and not by the title of the page it is in', () => {
    const index = buildIndex(docsOf(pages))
    expect(searchDocs(index, 'station ids').map(hit => hit.to)).toEqual(['/docs/usage/station_ids'])
    // `station` is in the page's title: the page answers it, its section only as text of the page it is in
    const station = searchDocs(index, 'station')
    expect(station.map(hit => [hit.kind, hit.score])).toEqual([[DOCS_PAGE_KIND, 10], [DOCS_SECTION_KIND, 3]])
    expect(searchDocs(index, 'compact').map(hit => hit.to)).toEqual(['/docs/usage/station_ids#the-compact-text'])
  })
})

describe('the entries of the changelog', () => {
  const sections = [
    { id: '_230-2027-05-05', depth: 2 as const, heading: '2.3.0 - 2027-05-05', text: '' },
    { id: 'added', depth: 3 as const, heading: 'Added', text: 'A new option.' },
    { id: 'fixed', depth: 3 as const, heading: 'Fixed', text: 'A crash since 1.0.0 (GH-7).' },
    { id: '_100-2026-01-01', depth: 2 as const, heading: '1.0.0 - 2026-01-01', text: '' },
    { id: 'fixed-1', depth: 3 as const, heading: 'Fixed', text: 'A typo.' },
  ]
  const page = (route: string) => ({ route, title: 'Changelog', description: '', lead: '', sections })

  it('are one for each version: the words and the headings under it are searched there, and the excerpt starts with the words', () => {
    const docs = docsOf([page('/docs/changelog')])
    expect(docs.map(doc => [doc.title, doc.to])).toEqual([
      ['Changelog', '/docs/changelog'],
      ['2.3.0 - 2027-05-05', '/docs/changelog#_230-2027-05-05'],
      ['1.0.0 - 2026-01-01', '/docs/changelog#_100-2026-01-01'],
    ])
    expect(docs[1]!.text).toBe('A new option. A crash since 1.0.0 (GH-7). Added Fixed')
    expect(docs[1]!.summary).toBe('A new option. A crash since 1.0.0 (GH-7).')
    // the `###` of any other page stay results
    expect(docsOf([page('/docs/usage/other')])).toHaveLength(1 + sections.length)
  })

  it('stand after every page and section where the query does not ask for them, however well they match', () => {
    const index = buildIndex([
      ...docsOf([page('/docs/changelog')]),
      // a page and a section that hold the words only in part, below what the versions score
      { kind: DOCS_PAGE_KIND, title: 'Upgrade', text: 'from 1.0.0', to: '/docs/upgrade' },
      { kind: DOCS_SECTION_KIND, title: 'Installation', text: 'from 1.0.0', to: '/docs/upgrade#installation' },
    ])
    // 2.3.0 has `0` in its title and `1` in its text, which scores above the two: it stands after them, and scores no more than the last
    expect(searchDocs(index, '1.0.0').map(hit => [hit.to, hit.score])).toEqual([
      ['/docs/changelog#_100-2026-01-01', 20],
      ['/docs/upgrade', 6],
      ['/docs/upgrade#installation', 6],
      ['/docs/changelog#_230-2027-05-05', 6],
    ])
    // the page's title is a word of the version's too: `changelog 1.0.0` asks for that version
    expect(searchDocs(index, 'changelog 1.0.0')[0]?.to).toBe('/docs/changelog#_100-2026-01-01')
    // what only the changelog has is found all the same
    expect(searchDocs(index, 'typo').map(hit => hit.to)).toEqual(['/docs/changelog#_100-2026-01-01'])
  })
})

describe('the titles that tell pages apart', () => {
  const pages = [
    { route: '/docs/data/provider/a/observation', title: 'Observation' },
    { route: '/docs/data/provider/a/observation/hourly', title: 'hourly' },
    { route: '/docs/data/provider/b/observation', title: 'Observation' },
    { route: '/docs/data/provider/b/observation/hourly', title: 'hourly' },
    { route: '/docs/data/provider/a', title: 'A' },
    { route: '/docs/data/provider/b', title: 'B' },
    { route: '/docs/usage/docker', title: 'Docker' },
  ]
  const parents = new Map([
    ['/docs/data/provider/a/observation', '/docs/data/provider/a'],
    ['/docs/data/provider/a/observation/hourly', '/docs/data/provider/a/observation'],
    ['/docs/data/provider/b/observation', '/docs/data/provider/b'],
    ['/docs/data/provider/b/observation/hourly', '/docs/data/provider/b/observation'],
  ])

  it('have the titles of the pages above them added, nearest last, only as far as it takes', () => {
    const named = qualifiedTitles(pages, parents)
    expect([...named.values()]).toEqual(['A / Observation', 'A / Observation / hourly', 'B / Observation', 'B / Observation / hourly', 'A', 'B', 'Docker'])
    // and a title nothing shares is left as it is
    expect(named.get('/docs/usage/docker')).toBe('Docker')
  })

  it('have the part of the documentation added to a page with no page above it that shares its title, and to no other (GH-4672)', () => {
    const radar = [
      { route: '/docs/web-app/radar', title: 'Radar' },
      { route: '/docs/data/provider/dwd', title: 'DWD' },
      { route: '/docs/data/provider/dwd/radar', title: 'Radar' },
      { route: '/docs/web-app/map', title: 'Map' },
    ]
    const above = new Map([['/docs/data/provider/dwd/radar', '/docs/data/provider/dwd']])
    const sections = new Map([['/docs/web-app/radar', 'Web app'], ['/docs/web-app/map', 'Web app']])
    const named = qualifiedTitles(radar, above, sections)
    expect(named.get('/docs/web-app/radar')).toBe('Web app / Radar')
    expect(named.get('/docs/data/provider/dwd/radar')).toBe('DWD / Radar')
    // a title nothing shares is its own, whatever its part
    expect(named.get('/docs/web-app/map')).toBe('Map')
    // and without the parts a page of the same title is as it was
    expect(qualifiedTitles(radar, above).get('/docs/web-app/radar')).toBe('Radar')
  })
})

describe('the ranking', () => {
  const hit = (kind: string, score: number, to: string) => ({ kind, title: to, context: '', summary: '', to, score })

  it('puts a page above a section of the same score, and a heading that is the word above a page whose title only holds it', () => {
    const ranked = rankDocs([hit(DOCS_SECTION_KIND, 10, 'section-exact'), hit(DOCS_PAGE_KIND, 10, 'page-exact'), hit(DOCS_PAGE_KIND, 6, 'page-holds'), hit(DOCS_SECTION_KIND, 8, 'section-starts'), hit(DOCS_SECTION_KIND, 3, 'text')])
    expect(ranked.map(entry => entry.to)).toEqual(['page-exact', 'section-exact', 'page-holds', 'section-starts', 'text'])
  })

  it('keeps the order of the pages for hits that rank alike', () => {
    expect(rankDocs([hit(DOCS_SECTION_KIND, 10, 'a'), hit(DOCS_SECTION_KIND, 10, 'b')]).map(entry => entry.to)).toEqual(['a', 'b'])
  })
})

describe('the other forms of a word', () => {
  it('are found by its stem, which keeps five letters', () => {
    expect(stemOf('interpolate')).toBe('interpol')
    expect(stemOf('interpolation')).toBe('interpol')
    expect(stemOf('summarize')).toBe('summar')
    expect(stemOf('statistics')).toBe('statistic')
    expect(stemOf('values')).toBe('value')
    // too short to cut, or no suffix of the list
    expect(stemOf('rates')).toBeNull()
    expect(stemOf('docker')).toBeNull()
    expect(stemOf('mcp')).toBeNull()
  })

  it('answer as a word that starts with the query, below the word itself', () => {
    const index = buildIndex([
      { kind: DOCS_SECTION_KIND, title: 'Interpolation', to: '/a' },
      { kind: DOCS_SECTION_KIND, title: 'interpolate', to: '/b' },
      { kind: DOCS_SECTION_KIND, title: 'Other', text: 'interpolated values', to: '/c' },
    ])
    expect(searchDocs(index, 'interpolate').map(found => [found.to, found.score])).toEqual([['/b', 10], ['/a', 8], ['/c', 2]])
  })
})

describe('an index that is none', () => {
  it('is not taken for one: the app\'s shell answers a missing file with a page', () => {
    expect(isSearchIndex('<!doctype html>')).toBe(false)
    expect(isSearchIndex(null)).toBe(false)
    expect(isSearchIndex({ docs: [], terms: [] })).toBe(false)
    expect(isSearchIndex({ docs: [], terms: [], postings: [] })).toBe(true)
  })
})

describe('the index for the visit', () => {
  const index = { docs: [], terms: [], postings: [] }
  afterEach(() => {
    forgetDocsIndex()
  })

  it('is loaded once, whoever asks while it is loading and after', async () => {
    const load = vi.fn(async () => index)
    const [first, second] = await Promise.all([docsIndex(load), docsIndex(load)])
    expect(first).toBe(index)
    expect(second).toBe(index)
    expect(await docsIndex(load)).toBe(index)
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('is asked for again after a load that failed or answered what is no index, and kept once it is there', async () => {
    expect(await docsIndex(async () => {
      throw new Error('offline')
    })).toBeNull()
    expect(await docsIndex(async () => '<!doctype html>')).toBeNull()
    const load = vi.fn(async () => index)
    expect(await docsIndex(load)).toBe(index)
    expect(await docsIndex(async () => null)).toBe(index)
    expect(load).toHaveBeenCalledTimes(1)
  })
})

describe('the rank of the documentation as a group', () => {
  const hit = (kind: string, score: number) => ({ kind, title: '', context: '', summary: '', to: kind + score, score })

  it('is the rank of the hit that comes first, with the bonus of a page that puts it there, as Enter takes it', () => {
    // a page whose title holds the word (6) is first, over a heading that starts with it (8): the group is as good as the page is ordered
    const hits = rankDocs([hit(DOCS_SECTION_KIND, 8), hit(DOCS_PAGE_KIND, 6)])
    expect(hits[0]!.kind).toBe(DOCS_PAGE_KIND)
    expect(rankOfDocs(hits, 1)).toBeCloseTo(0.9)
    expect(rankOfDocs([hit(DOCS_PAGE_KIND, 10)], 1)).toBe(1)
    expect(rankOfDocs([hit(DOCS_SECTION_KIND, 3)], 1)).toBeCloseTo(0.3)
    expect(rankOfDocs([], 1)).toBe(0)
  })
})

describe('the words of a text', () => {
  it('are counted once however often they are typed, as the search counts a query', () => {
    expect(wordCount('rate rate')).toBe(1)
    expect(wordCount('Rate limit RATE')).toBe(2)
    expect(wordCount('a')).toBe(0)
    expect(wordCount('')).toBe(0)
  })
})
