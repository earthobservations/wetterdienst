// What the search finds (GH-3518): the matching of the command palette (AppCommandPalette.vue), apart from the
// component so that a test can hold it.

import type { PlaceMatch } from '../../shared/utils/places'
import type { Hit } from './search-index'

export interface PaletteItem {
  id: string
  label: string
  /** One line that says what it is for */
  description?: string
  /** What a screen reader says before the name, for what the icon says to the eye (a saved place's star, GH-5325) */
  mark?: string
  /** More words it is found by, which it does not show (a provider's English name, a language's code) */
  keywords?: string
  icon?: string
  tile?: string
  /** A place of the app, or another site (`external`) */
  to?: string
  external?: boolean
  /** An action: a theme, a language */
  run?: () => void
  /** The current theme or language: marked, and still choosable */
  current?: boolean
  /** The last item of a group that has more results than it shows: it leads to the page that has them all */
  more?: boolean
  /** The language of the words it shows, where they are not the interface's (the documentation is English): a screen reader speaks them as that language */
  lang?: string
  /** An action that leaves the search open: the dialog stays, and the action says what it is doing (GH-3790: the search of all networks for an id) */
  keepOpen?: boolean
  /** A result that answers the text before the one typed now (GH-4775): it stays in the list until the answer of the text now is there, and Enter does not take it */
  stale?: boolean
}

export interface PaletteGroup {
  id: string
  label: string
  items: PaletteItem[]
  /**
   * How well the best of its items answers the text (`RANK`): the groups are shown best first. Left out where no text is typed, and the groups
   * then keep `GROUP_ORDER`.
   */
  rank?: number
  /** The documentation, where the page or section Enter would take has the text in neither its title, its headings nor its address: it only mentions it (GH-5374) */
  mentionsOnly?: boolean
  /** How many results there are where the group shows only some of them and has no page for the rest, which the live region says (GH-5325) */
  total?: number
  /** The words a text names the whole group by (`language`, `theme`): a text that is one of them is an exact match for the group's actions */
  names?: string[]
}

// the letters that Unicode does not take apart into a letter and a mark, to what they are written with without the accent (as `util/names.py`)
const PLAIN_LETTERS: Record<string, string> = { ø: 'o', đ: 'd', ð: 'd', ł: 'l', ħ: 'h', ı: 'i', ŧ: 't', ĸ: 'k', æ: 'ae', œ: 'oe', þ: 'th', ß: 'ss' }

/** Lower case, without accents: `München` is found by `munchen`, `Čeština` by `cestina`, `Łódź` by `lodz` */
export function fold(text: string): string {
  return text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/[øđðłħıŧĸæœþß]/g, letter => PLAIN_LETTERS[letter]!)
}

const SPELLED_LETTERS: Record<string, string> = { ä: 'ae', ö: 'oe', ü: 'ue', å: 'aa', ø: 'oe' }

/** As {@link fold}, with the umlauts and the Nordic letters written out: `München` is found by `muenchen`, `Tromsø` by `tromsoe` */
export function foldSpelled(text: string): string {
  return fold(text.replace(/[äöüåø]/gi, letter => SPELLED_LETTERS[letter.toLowerCase()]!))
}

function scoreFolded(item: PaletteItem, query: string, fold: (text: string) => string): number | null {
  const words = fold(query).split(/\s+/).filter(Boolean)
  if (!words.length)
    return 0
  const label = fold(item.label)
  const all = `${label} ${fold(item.description ?? '')} ${fold(item.keywords ?? '')}`
  if (!words.every(word => all.includes(word)))
    return null
  const whole = words.join(' ')
  if (label.startsWith(whole))
    return 3
  if (label.split(/[\s(-]+/).some(part => part.startsWith(words[0]!)))
    return 2
  return label.includes(words[0]!) ? 1 : 0
}

/**
 * How well an item answers a query, or null for not at all. Every word of the query has to be in its name, its
 * description or its keywords; a name that starts with the query comes first, then one that holds it, then the rest.
 */
export function scoreOf(item: PaletteItem, query: string): number | null {
  const plain = scoreFolded(item, query, fold)
  // a name with an umlaut or a Nordic letter is also typed written out (`muenchen`), as the list searches take it
  if (!/[äöüåø]/i.test(item.label))
    return plain
  const spelled = scoreFolded(item, query, foldSpelled)
  return plain === null ? spelled : Math.max(plain, spelled ?? 0)
}

/**
 * How well the groups answer a text, on one scale (GH-3419: the groups are shown best first, `orderGroups`). An index's hit is its score over the most it could have
 * (10 for each word of the text: a title that is the word), so 1 at most; an item of the pages and actions is `scoreOf`, from 0 to 3, at most 0.9; what the text names exactly is
 * above all of them, and a point typed in above that. The places of OpenStreetMap are ranked as the rest are, by how their name answers and by what they are (`rankOfPlace`). The stations the server matched by name are at least `STATION_FLOOR`: the server found them, whatever their line says.
 */
export const RANK = {
  point: 3,
  /** A saved place that matches (`scoreOfSaved`), which is one whose name, or a word of it, starts with the text: before the places and stations, which are 1 at most (GH-5325) */
  saved: 1.05,
  /** A text that is the name of an item (`dark`, `deutsch`) or of its group (`language`, `theme`) */
  exact: 1.5,
  /** The offer to search every network for an id that is typed as an id (a WMO number, a code in capitals): after the stations, before what only mentions it */
  idOffer: 0.35,
  /** The same offer for four letters that may as well be a word (`eddh`): after everything that answers, as it has always been */
  idOfferWord: 0.2,
} as const

/** What a station that the server matched by name is worth at least, its line saying nothing of the text */
export const STATION_FLOOR = 0.4

/**
 * The rank of an item of the pages and actions, and of a station, by its `scoreOf`: 3 is a name that starts with the text, 0 a text that is only in the description or the keywords.
 * None of them is above 0.9, which an entry of the documentation (or of the words of the app) whose title is the text is: `docker` is the page, not the station `DOCKER RIVER`,
 * `mcp` the MCP server and not `MCPHERSON`. A name the text is exactly is `RANK.exact`.
 */
export function rankOfScore(score: number): number {
  return [0.3, 0.5, 0.7, 0.9][Math.min(3, Math.max(0, score))]!
}

/** The kinds of place that are a settlement or an area, which a text is likely to mean by its name (`Hamburg`): the others (a mountain, a river, an airport) are found by their names as well, and mean less */
const AREA_KINDS: ReadonlySet<string> = new Set(['city', 'town', 'village', 'hamlet', 'district', 'county', 'region', 'country'])

/**
 * The rank of a place of OpenStreetMap (GH-3419): the live Photon answers almost any word with something (`docker` is a district, `statistics` an office), and a place is
 * not above the documentation for that. A settlement or an area whose name is the text is 1, which ties with a title of the documentation that is the text, and
 * the tie is `GROUP_ORDER`'s, so that `Hamburg` has the place first; one whose name starts with the text 0.9, the rest 0.3. Any other kind of place is 0.3 at most.
 */
export function rankOfPlace(place: Pick<PlaceMatch, 'name' | 'kind'>, query: string): number {
  const whole = oneSpaced(fold(query))
  if (!AREA_KINDS.has(place.kind) || !whole)
    return 0.3
  const names = spellings(place.name)
  return names.includes(whole) ? 1 : names.some(name => name.startsWith(whole)) ? 0.9 : 0.3
}

function oneSpaced(text: string): string {
  return text.trim().split(/\s+/).join(' ')
}

/** The ways a name is typed, folded: without its accents (`zurich`), and with its umlauts and Nordic letters written out (`zuerich`, GH-5114) */
function spellings(name: string): string[] {
  return [oneSpaced(fold(name)), oneSpaced(foldSpelled(name))]
}

/** The rank of a group of places: the best of them */
export function rankOfPlaces(places: ReadonlyArray<Pick<PlaceMatch, 'name' | 'kind'>>, query: string): number {
  return Math.max(0, ...places.map(place => rankOfPlace(place, query)))
}

/** The rank of a group of an index's hits (`Hit.score`) for a text of `words` words: the best of them, as a share of the best a hit could have */
export function rankOfHits(hits: ReadonlyArray<Pick<Hit, 'score'>>, words: number): number {
  const best = Math.max(0, ...hits.map(hit => hit.score))
  return Math.min(1, best / (10 * Math.max(1, words)))
}

/** Whether a text is the whole name of an item (folded): `Dark` for `dark` */
function isName(item: PaletteItem, query: string): boolean {
  const whole = oneSpaced(fold(query))
  return !!whole && spellings(item.label).includes(whole)
}

/** The rank of a group of the pages and actions for a text: the best of its items, and `RANK.exact` where the text names an item or the group */
export function rankOfItems(group: PaletteGroup, query: string): number {
  const whole = oneSpaced(fold(query))
  if (group.names?.some(name => spellings(name).includes(whole)) || group.items.some(item => isName(item, query)))
    return RANK.exact
  return Math.max(...group.items.map(item => rankOfScore(scoreOf(item, query) ?? 0)))
}

/** The groups with the items that answer the query, best first within a group, each with its rank; a group with none is left out */
export function filterGroups(groups: PaletteGroup[], query: string): PaletteGroup[] {
  return groups
    .map((group) => {
      const scored = group.items
        .map((item, index) => ({ item, index, score: scoreOf(item, query) }))
        .filter((entry): entry is { item: PaletteItem, index: number, score: number } => entry.score !== null)
        // the item that is the name comes first, whatever the score the matching gave an item of the same start
        .sort((a, b) => Number(isName(b.item, query)) - Number(isName(a.item, query)) || b.score - a.score || a.index - b.index)
      const matched = { ...group, items: scored.map(entry => entry.item) }
      return query.trim() && matched.items.length ? { ...matched, rank: rankOfItems(matched, query) } : matched
    })
    .filter(group => group.items.length > 0)
}

// ------------------------------------------------------------------------------------------------ the groups (GH-3790)

/**
 * The order of the groups, which follows what a reader most likely means: a point they typed, then their saved places, then the places OpenStreetMap has for a name, then stations (the three networks whose
 * lists are matched by name, then the stations of every network that carry an id typed in; the offer of that search for four letters, which are as
 * often a word, is after the words), then the
 * pages (which a name finds: `glossary` is the Glossary before any text that says the word), then the words of the app and,
 * last, the actions. A group that is not named comes last.
 */
export const GROUP_ORDER = [
  'place',
  'saved',
  'places-osm',
  'stations-forecast',
  'stations-measured',
  'stations-ghcn',
  'station-ids',
  'tools',
  'reference',
  'providers',
  'project',
  'questions',
  'measurement',
  'method',
  'glossary',
  'docs',
  'settings',
  'station-ids-icao',
  'theme',
  'language',
] as const

/**
 * The groups best first (GH-3419): by the rank of the best item of each, the groups that rank alike (and all of them where no text is typed, which ranks none) in
 * `GROUP_ORDER`, the order of the groups of one kind kept, a group with no items left out. The items of a group keep their order.
 */
export function orderGroups(groups: PaletteGroup[]): PaletteGroup[] {
  const place = (group: PaletteGroup) => {
    const at = (GROUP_ORDER as readonly string[]).indexOf(group.id)
    return at === -1 ? GROUP_ORDER.length : at
  }
  return groups
    .map((group, index) => ({ group, index }))
    .filter(({ group }) => group.items.length > 0)
    .sort((a, b) => (b.group.rank ?? 0) - (a.group.rank ?? 0) || place(a.group) - place(b.group) || a.index - b.index)
    .map(({ group }) => group)
}

/**
 * The groups with the rows that were there in the order they were in (`ids`, first to last), and what has arrived since below them: a group's new
 * rows at its end, a new group after the ones that were there. For the rows a pointer is over, which must not move from under it (GH-5306).
 */
export function keepOrder(groups: PaletteGroup[], ids: readonly string[]): PaletteGroup[] {
  const at = new Map(ids.map((id, index) => [id, index]))
  const of = (item: PaletteItem) => at.get(item.id) ?? ids.length
  const first = (group: PaletteGroup) => Math.min(...group.items.map(of))
  return groups.map(group => ({ ...group, items: [...group.items].sort((a, b) => of(a) - of(b)) })).sort((a, b) => first(a) - first(b))
}

/**
 * How well a saved place answers a text, by the names it has (the reader's and the town's or station's own): null unless each word of the text starts a
 * word of one of them (after a space, a hyphen, a slash, an apostrophe), so that `ulm` is no match of `Kulmbach` and Enter never takes a saved place
 * for the middle of its name; 4 where a name is the text, 3 where it starts with it, 2 else
 */
export function scoreOfSaved(names: readonly string[], query: string): number | null {
  let best: number | null = null
  for (const name of names) {
    for (const folded of [fold, foldSpelled]) {
      const whole = oneSpaced(folded(query))
      const label = oneSpaced(folded(name))
      const startsAWord = (word: string) => {
        for (let at = label.indexOf(word); at !== -1; at = label.indexOf(word, at + 1)) {
          if (at === 0 || !/[\p{L}\p{N}]/u.test(label[at - 1]!))
            return true
        }
        return false
      }
      if (!whole || !whole.split(' ').every(startsAWord))
        continue
      best = Math.max(best ?? 0, label === whole ? 4 : label.startsWith(whole) ? 3 : 2)
    }
  }
  return best
}

/** How many results each group of the words of the app shows before its "more" */
export const GROUP_LIMITS: Record<string, number> = {
  // the stations of each network the search matches by name (GH-3790)
  stations: 3,
  // the saved places (GH-5325): the rest of them open in place, as they have no page of their own
  saved: 5,
  questions: 4,
  measurement: 3,
  method: 3,
  glossary: 4,
  docs: 5,
  settings: 3,
  project: 3,
}

/**
 * The few results a group shows. Where there are more than `limit`, the first `limit` stay and a last item, which the
 * caller makes (`more`, told how many are left out), leads to the page that has them all. A group that is one result
 * over the limit shows it: a "1 more" is no shorter than the result.
 */
export function limitItems(items: PaletteItem[], limit: number, more?: (hidden: number) => PaletteItem): PaletteItem[] {
  if (items.length <= limit + 1)
    return items
  const shown = items.slice(0, limit)
  return more ? [...shown, more(items.length - limit)] : shown
}

/**
 * The few results of a kind whose total is known without having all of them (the stations the server counted, GH-3790): `items` are the
 * best ones, at least `limit + 1` of them where there are so many. As `limitItems`, a group one over its limit shows that result; past
 * it the first `limit` stay and a last item, which the caller makes (`more`, told how many are left out), leads on.
 */
export function limitCounted(items: PaletteItem[], total: number, limit: number, more?: (hidden: number) => PaletteItem): PaletteItem[] {
  if (total <= limit + 1)
    return items.slice(0, total)
  const shown = items.slice(0, limit)
  return more ? [...shown, more(total - limit)] : shown
}

/** The line under a result of the app's own words: where in the page it is, then what it says */
export function hitDescription(hit: Pick<Hit, 'context' | 'summary'>): string {
  return [hit.context, hit.summary].filter(Boolean).join(' · ')
}

/** A result of the app's own words as an item of the search: it leads to its page and anchor */
export function itemOfHit(hit: Hit, icon: string, lang?: string): PaletteItem {
  return { id: `hit-${hit.to}`, label: hit.title, description: hitDescription(hit) || undefined, icon, to: hit.to, ...(lang ? { lang } : {}) }
}

/** How the live region says what there is: the number of results, then the number in each group (`label`, the group's name) */
export function countsByGroup(groups: PaletteGroup[], say: (group: string, count: number, total?: number) => string): string {
  return groups.map(group => say(group.label, group.items.filter(item => !item.more).length, group.total)).join('. ')
}
