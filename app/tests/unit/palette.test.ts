import type { PaletteGroup } from '../../app/utils/palette'
import type { Hit } from '../../app/utils/search-index'
import { describe, expect, it } from 'vitest'
import { countsByGroup, filterGroups, fold, foldSpelled, GROUP_LIMITS, GROUP_ORDER, hitDescription, itemOfHit, keepOrder, limitCounted, limitItems, orderGroups, RANK, rankOfHits, rankOfItems, rankOfPlace, rankOfPlaces, rankOfScore, scoreOf, scoreOfSaved, STATION_FLOOR } from '../../app/utils/palette'

// What the search finds (GH-3518, AppCommandPalette.vue)

const item = (label: string, description?: string, keywords?: string) => ({ id: label, label, description, keywords })

describe('the matching of the search', () => {
  it('ignores case and accents', () => {
    expect(fold('München Čeština')).toBe('munchen cestina')
    // letters that Unicode does not take apart, and the spelling without umlauts
    expect(fold('Łódź Tromsø Diyarbakır')).toBe('lodz tromso diyarbakir')
    expect(foldSpelled('München Tromsø')).toBe('muenchen tromsoe')
    for (const [label, query] of [['München Stadt', 'muenchen'], ['Zürich', 'zuerich'], ['Tromsø', 'tromsoe'], ['München-Stadt', 'munchen']] as const)
      expect(scoreOf({ label } as Parameters<typeof scoreOf>[0], query)).toBe(3)
    expect(scoreOf(item('Čeština'), 'cest')).not.toBeNull()
    expect(scoreOf(item('Klimastreifen'), 'KLIMA')).not.toBeNull()
  })

  it('finds by the description and the keywords, and wants every word', () => {
    expect(scoreOf(item('Glossary', 'What each parameter measures'), 'parameter')).not.toBeNull()
    expect(scoreOf(item('DWD', 'German Weather Service', 'dwd germany'), 'germany')).not.toBeNull()
    expect(scoreOf(item('Glossary', 'What each parameter measures'), 'parameter unit')).toBeNull()
  })

  it('puts a name that starts with the text before one that holds it, and that before a description', () => {
    const start = scoreOf(item('Forecast'), 'fore')!
    const word = scoreOf(item('Weather forecast'), 'fore')!
    const inside = scoreOf(item('Beforehand'), 'fore')!
    const described = scoreOf(item('Stripes', 'Your region as a forecast'), 'fore')!
    expect(start).toBeGreaterThan(word)
    expect(word).toBeGreaterThan(inside)
    expect(inside).toBeGreaterThan(described)
  })

  it('keeps every item for no text, and drops the groups that have none left', () => {
    const groups: PaletteGroup[] = [
      { id: 'a', label: 'A', items: [item('Forecast'), item('Explorer')] },
      { id: 'b', label: 'B', items: [item('Glossary')] },
    ]
    expect(filterGroups(groups, '  ')).toEqual(groups)
    const found = filterGroups(groups, 'gloss')
    expect(found.map(group => group.id)).toEqual(['b'])
  })

  it('orders the items of a group by how well they match, and keeps their order where they match alike', () => {
    const groups: PaletteGroup[] = [{ id: 'a', label: 'A', items: [item('Weather forecast'), item('Forecast'), item('Forest')] }]
    expect(filterGroups(groups, 'fore')[0]!.items.map(entry => entry.label)).toEqual(['Forecast', 'Forest', 'Weather forecast'])
  })
})

// The groups of the words of the app (GH-3790)

const hit = (title: string, to: string, extra: Partial<Hit> = {}): Hit => ({ kind: 'measurement', title, context: '', summary: '', to, score: 1, ...extra })

describe('the order of the groups', () => {
  const group = (id: string, ...labels: string[]): PaletteGroup => ({ id, label: id, items: labels.map(label => item(label)) })

  it('puts a point first, then the saved places, then the places of OpenStreetMap, then the stations, then the pages, then the words of the app, then the actions', () => {
    const shuffled = [group('language', 'x'), group('glossary', 'x'), group('docs', 'x'), group('project', 'x'), group('station-ids', 'x'), group('station-ids-icao', 'x'), group('place', 'x'), group('saved', 'x'), group('places-osm', 'x'), group('settings', 'x'), group('tools', 'x'), group('stations-ghcn', 'x'), group('stations-forecast', 'x'), group('stations-measured', 'x'), group('questions', 'x'), group('measurement', 'x'), group('method', 'x'), group('reference', 'x'), group('providers', 'x'), group('theme', 'x')]
    expect(orderGroups(shuffled).map(entry => entry.id)).toEqual([...GROUP_ORDER])
  })

  it('leaves out a group with no items, and puts one that is not named last, keeping the order of those it does not know', () => {
    const ordered = orderGroups([group('other-b', 'x'), group('empty'), group('tools', 'x'), group('other-a', 'x'), group('place', 'x')])
    expect(ordered.map(entry => entry.id)).toEqual(['place', 'tools', 'other-b', 'other-a'])
  })
})

describe('the rows held where they are under a mouse (GH-5306)', () => {
  const rows = (groups: PaletteGroup[]) => groups.map(group => group.items.map(entry => entry.label))
  const group = (id: string, ...labels: string[]): PaletteGroup => ({ id, label: id, items: labels.map(label => ({ ...item(label), id: label })) })

  it('lists what has arrived since below what was there: a group\'s rows at its end, a new group after the others', () => {
    expect(rows(keepOrder([group('places', 'town'), group('docs', 'new', 'a', 'b'), group('tools', 'c')], ['a', 'b', 'c']))).toEqual([['a', 'b', 'new'], ['c'], ['town']])
  })

  it('keeps what came first under the hold above what comes after it', () => {
    expect(rows(keepOrder([group('places', 'town'), group('stations', 'station'), group('docs', 'a')], ['a', 'station']))).toEqual([['a'], ['station'], ['town']])
  })
})

// The groups best first (GH-3419): by the rank of the best item, ties in GROUP_ORDER, what the text names exactly above all of it
describe('the groups best first', () => {
  const group = (id: string, rank: number | undefined, ...labels: string[]): PaletteGroup => ({ id, label: id, rank, items: labels.map(label => item(label)) })

  it('puts the group with the best match first, and keeps GROUP_ORDER for groups that rank alike and for all of them where nothing is typed', () => {
    const ordered = orderGroups([group('theme', 0.3, 'x'), group('docs', 0.8, 'x'), group('glossary', 0.8, 'x'), group('tools', 0.3, 'x'), group('stations-forecast', 1.2, 'x')])
    expect(ordered.map(entry => entry.id)).toEqual(['stations-forecast', 'glossary', 'docs', 'tools', 'theme'])
    expect(orderGroups([group('theme', undefined, 'x'), group('docs', undefined, 'x'), group('tools', undefined, 'x')]).map(entry => entry.id)).toEqual(['tools', 'docs', 'theme'])
  })

  it('keeps the items of a group as they are', () => {
    const [first] = orderGroups([group('docs', 0.9, 'b', 'a', 'c')])
    expect(first!.items.map(entry => entry.label)).toEqual(['b', 'a', 'c'])
  })

  it('ranks the hits of an index by the best of them over the most a hit could have, so that a title of every word is 1', () => {
    expect(rankOfHits([{ score: 10 }, { score: 3 }], 1)).toBe(1)
    expect(rankOfHits([{ score: 20 }], 2)).toBe(1)
    expect(rankOfHits([{ score: 13 }], 2)).toBeCloseTo(0.65)
    expect(rankOfHits([], 1)).toBe(0)
    expect(rankOfHits([{ score: 30 }], 1)).toBe(1)
  })

  it('ranks the items of the pages and actions by how their name answers, below what the text names exactly', () => {
    expect([0, 1, 2, 3].map(rankOfScore)).toEqual([0.3, 0.5, 0.7, 0.9])
    // an entry whose title is the text (1) is above an item whose name only starts with it, which `docker` is for the station `DOCKER RIVER`; a text only in a description is below the stations the server found
    expect(rankOfScore(3)).toBeLessThan(rankOfHits([{ score: 10 }], 1))
    expect(rankOfScore(0)).toBeLessThan(STATION_FLOOR)
    expect(RANK.exact).toBeGreaterThan(rankOfScore(3))
    expect(RANK.idOffer).toBeLessThan(STATION_FLOOR)
    expect(RANK.idOffer).toBeGreaterThan(rankOfScore(0) - 0.01)
    expect(RANK.idOfferWord).toBeLessThan(rankOfScore(0))
  })

  const themes: PaletteGroup = { id: 'theme', label: 'Appearance', names: ['Appearance', 'theme'], items: [item('System', undefined, 'Appearance theme'), item('Light', undefined, 'Appearance theme'), item('Dark', undefined, 'Appearance theme')] }
  const languages: PaletteGroup = { id: 'language', label: 'Language', names: ['Language', 'language'], items: [item('English', undefined, 'en Language'), item('Deutsch', undefined, 'de Language')] }

  it('ranks an action the text names, or the group it is in by its title, above everything that can be found', () => {
    for (const [query, group] of [['dark', themes], ['Dark', themes], ['light', themes], ['theme', themes], ['appearance', themes], ['deutsch', languages], ['english', languages], ['language', languages]] as const)
      expect(filterGroups([group], query)[0]!.rank, query).toBe(RANK.exact)
    // and it is the first of its group, which is what Enter runs
    expect(filterGroups([themes], 'dark')[0]!.items[0]!.label).toBe('Dark')
    expect(filterGroups([languages], 'deutsch')[0]!.items[0]!.label).toBe('Deutsch')
  })

  it('ranks an action by its score where the text only starts or holds its name', () => {
    expect(filterGroups([themes], 'dar')[0]!.rank).toBe(rankOfScore(3))
    expect(filterGroups([themes], 'ark')[0]!.rank).toBe(rankOfScore(1))
    expect(rankOfItems(themes, 'zzz')).toBe(rankOfScore(0))
  })

  it('puts the named action above a documentation hit whatever it scores, and a title that is the text above a name that starts with it', () => {
    const docs: PaletteGroup = { id: 'docs', label: 'Documentation', rank: rankOfHits([{ score: 10 }], 1), items: [item('Dark mode')] }
    const tools: PaletteGroup = { id: 'tools', label: 'Tools', rank: rankOfScore(3), items: [item('Darkroom')] }
    const ordered = orderGroups([docs, tools, ...filterGroups([themes, languages], 'dark')])
    expect(ordered.map(entry => entry.id)).toEqual(['theme', 'docs', 'tools'])
    expect(ordered[0]!.items[0]!.label).toBe('Dark')
  })

  it('gives no rank where nothing is typed', () => {
    expect(filterGroups([themes], '  ')[0]!.rank).toBeUndefined()
  })
})

// The places of OpenStreetMap on the same scale (GH-3419): the live Photon answers almost any word, so a place is no longer above everything
describe('the rank of a place', () => {
  const place = (name: string, kind: string) => ({ name, kind: kind as 'city' })

  it('is 1 for a settlement or an area whose name is the text, folded, which ties with a title of the documentation', () => {
    for (const kind of ['city', 'town', 'village', 'hamlet', 'district', 'county', 'region', 'country'])
      expect(rankOfPlace(place('Hamburg', kind), 'hamburg'), kind).toBe(1)
    expect(rankOfPlace(place('München', 'city'), 'munchen')).toBe(1)
    expect(rankOfPlace(place('Bad Tölz', 'town'), '  BAD  tolz ')).toBe(1)
    expect(rankOfPlace(place('Docker', 'district'), 'docker')).toBe(rankOfHits([{ score: 10 }], 1))
  })

  it('is 0.9 where the name starts with the text, and 0.3 for any other settlement or area', () => {
    expect(rankOfPlace(place('Hamburg-Altona', 'district'), 'hamburg')).toBe(0.9)
    expect(rankOfPlace(place('Landkreis Bad Tölz', 'county'), 'bad tölz')).toBe(0.3)
    expect(rankOfPlace(place('Neu Hamburg', 'town'), 'hamburg')).toBe(0.3)
  })

  it('is 0.3 at most for any other kind of place, a name that is the text included, so that it never beats a page of the documentation', () => {
    for (const kind of ['island', 'mountain', 'water', 'airport'])
      expect(rankOfPlace(place('Docker', kind), 'docker'), kind).toBe(0.3)
    expect(rankOfPlace(place('Docker River', 'water'), 'docker')).toBeLessThan(rankOfHits([{ score: 10 }], 1))
  })

  it('takes an umlaut or a Nordic letter written out as the name, as it takes it without (GH-5114)', () => {
    for (const [name, typed] of [['Zürich', 'zuerich'], ['München', 'Muenchen'], ['Tromsø', 'tromsoe'], ['Zürich', 'zurich'], ['Zürich', 'Zürich']] as const)
      expect(rankOfPlace(place(name, 'city'), typed), typed).toBe(1)
    expect(rankOfPlace(place('Zürichberg', 'district'), 'zueri')).toBe(0.9)
  })

  it('reads no umlaut into a name that writes its two letters (GH-5114)', () => {
    for (const name of ['Samuel', 'Joensuu', 'Israel']) {
      expect(rankOfPlace(place(name, 'city'), name), name).toBe(1)
      expect(rankOfPlace(place(name, 'city'), name.slice(0, -1)), name).toBe(0.9)
    }
    expect(rankOfPlace(place('Samül', 'city'), 'samul')).toBe(1)
    expect(rankOfPlace(place('Samuel', 'city'), 'samul')).toBe(0.3)
  })

  it('is the best of the places for a group, and none for none', () => {
    expect(rankOfPlaces([place('Docker River', 'water'), place('Docker', 'district')], 'docker')).toBe(1)
    expect(rankOfPlaces([place('Docker River', 'water')], 'docker')).toBe(0.3)
    expect(rankOfPlaces([], 'docker')).toBe(0)
  })

  it('puts a place whose name is the text first among groups that rank 1, and below a page that the text names and the place does not', () => {
    const group = (id: string, rank: number): PaletteGroup => ({ id, label: id, rank, items: [item('x')] })
    expect(orderGroups([group('docs', 1), group('places-osm', 1), group('glossary', 1)]).map(entry => entry.id)).toEqual(['places-osm', 'glossary', 'docs'])
    expect(orderGroups([group('places-osm', 0.3), group('docs', 1)]).map(entry => entry.id)).toEqual(['docs', 'places-osm'])
  })
})

describe('the few results of a group', () => {
  const items = ['a', 'b', 'c', 'd', 'e', 'f'].map(label => item(label))
  const more = (hidden: number) => ({ id: 'more', label: `${hidden} more`, more: true })

  it('shows all of them up to the limit', () => {
    expect(limitItems(items.slice(0, 3), 3, more)).toHaveLength(3)
  })

  it('shows the one that is just over the limit, since "1 more" is no shorter than it', () => {
    expect(limitItems(items.slice(0, 4), 3, more).map(entry => entry.label)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('shows the limit and a last item that says how many are left, and leads to the page that has them', () => {
    const limited = limitItems(items, 3, more)
    expect(limited.map(entry => entry.label)).toEqual(['a', 'b', 'c', '3 more'])
    expect(limited.at(-1)!.more).toBe(true)
  })

  it('cuts at the limit where the group has no page of its own to lead to', () => {
    expect(limitItems(items, 3).map(entry => entry.label)).toEqual(['a', 'b', 'c'])
  })

  it('has a limit for each group of the words of the app and for the stations of each network', () => {
    for (const id of ['stations', 'questions', 'measurement', 'method', 'glossary', 'settings', 'project'])
      expect(GROUP_LIMITS[id], id).toBeGreaterThan(0)
  })
})

describe('the few stations of a network, whose total the server counted', () => {
  // the server gives the best limit + 1 of them, however many there are
  const best = ['a', 'b', 'c', 'd'].map(label => item(label))
  const more = (hidden: number) => ({ id: 'more', label: `${hidden} more`, more: true })

  it('shows all of them where there are no more than the limit and one', () => {
    expect(limitCounted(best.slice(0, 2), 2, 3, more).map(entry => entry.label)).toEqual(['a', 'b'])
    expect(limitCounted(best, 4, 3, more).map(entry => entry.label)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('shows the limit and says how many there are besides, from the total and not from the few it was given', () => {
    const limited = limitCounted(best, 133, 3, more)
    expect(limited.map(entry => entry.label)).toEqual(['a', 'b', 'c', '130 more'])
    expect(limited.at(-1)!.more).toBe(true)
  })

  it('cuts at the limit where there is nowhere to lead to', () => {
    expect(limitCounted(best, 133, 3).map(entry => entry.label)).toEqual(['a', 'b', 'c'])
  })
})

describe('a result of the words of the app', () => {
  it('leads to its page and anchor, with the part of the page and what it says under its name', () => {
    const found = itemOfHit(hit('Wind', '/measurement#wind', { context: 'How it is measured', summary: 'Anemometers measure the speed' }), 'i-ph-ruler')
    expect(found).toMatchObject({ label: 'Wind', description: 'How it is measured · Anemometers measure the speed', to: '/measurement#wind', icon: 'i-ph-ruler' })
    expect(found.external).toBeUndefined()
    expect(found.run).toBeUndefined()
  })

  it('has one line under its name from what it has, none where it has nothing', () => {
    expect(hitDescription({ context: '', summary: 'Only a summary' })).toBe('Only a summary')
    expect(hitDescription({ context: 'Units', summary: '' })).toBe('Units')
    expect(itemOfHit(hit('Bare', '/x'), 'i-ph-ruler').description).toBeUndefined()
  })

  it('is told apart by its target: two parts of one entry are one result', () => {
    expect(itemOfHit(hit('A', '/measurement#a'), 'i').id).toBe('hit-/measurement#a')
  })
})

describe('what the live region says of the groups', () => {
  it('names each group with the number of its results, not counting the option that leads on', () => {
    const groups: PaletteGroup[] = [
      { id: 'glossary', label: 'Glossary', items: [item('a'), item('b'), { id: 'more', label: '5 more', more: true }] },
      { id: 'settings', label: 'Settings', items: [item('c')] },
    ]
    expect(countsByGroup(groups, (name, count) => `${name}: ${count}`)).toBe('Glossary: 2. Settings: 1')
  })
})

describe('an item that is named with its umlauts written out (GH-5114)', () => {
  it('is the exact name, and comes first', () => {
    const group = { id: 'tools', label: 'Tools', items: [item('Zürich airport'), item('Zürich')] }
    expect(rankOfItems(group, 'zuerich')).toBe(RANK.exact)
    expect(filterGroups([group], 'zuerich')[0]!.items.map(entry => entry.label)).toEqual(['Zürich', 'Zürich airport'])
  })
})

describe('a saved place as a match (GH-5325)', () => {
  it('matches by the start of a word of either name, the name itself above the rest', () => {
    expect(scoreOfSaved(['Hamburg'], 'hamburg')).toBe(4)
    expect(scoreOfSaved(['Hamburg-Altona'], 'hamburg')).toBe(3)
    expect(scoreOfSaved(['Oma in Bad Tölz'], 'toelz')).toBe(2)
    expect(scoreOfSaved(['Work', 'Köln'], 'koeln')).toBe(4)
    expect(scoreOfSaved(['Kulmbach'], 'ulm')).toBeNull()
    expect(scoreOfSaved(['Bad Kulmbach'], 'bad ulm')).toBeNull()
    for (const [name, text] of [['Leipzig/Halle', 'halle'], ['Münster/Osnabrück', 'osnabrueck'], ['St. Peter-Ording', 'peter-ording'], ['Flughafen Köln-Bonn', 'koln-bonn'], ['L\'Aquila', 'aquila']] as const)
      expect(scoreOfSaved([name], text), name).toBe(2)
  })
})
