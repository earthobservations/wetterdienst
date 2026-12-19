/**
 * The citation of a request's data (GH-4801), as BibTeX: who published it (the provider, by its own name), what it is, the version of wetterdienst it was read
 * with, the day, the address of the request and the licence. The words of the plain text beside it are the page's (they are translated); BibTeX is code and is not.
 * Pure, so that a unit test calls it with plain values.
 */

export interface BibtexInput {
  /** The provider by its own name, as `GET /api/providers` has it (`Deutscher Wetterdienst`); null where the list is not there */
  author: string | null
  /** What the data is, from the ids of the request: `daily/climate_summary: temperature_air_mean_2m, station 00011` */
  title: string
  /** The version of wetterdienst that answered, or null where it did not say */
  version: string | null
  /** The day it was read, `2026-12-17` (UTC) */
  retrieved: string
  /** The address of the request */
  url: string
  licence: { name: string, url: string } | null
  /** The credit line the provider asks for, as it states it */
  credit: string | null
  /** Values calculated for a point from the stations around it, not measured there */
  estimate?: 'interpolate' | 'summarize' | null
}

/** A text as BibTeX writes it in a braced field: the characters TeX reads as commands, and a brace of the text, are written plainly */
export function bibtexEscape(text: string): string {
  return text.replace(/[\\{}&%$#_~^]/g, character => ({
    '\\': '\\textbackslash{}',
    '{': '\\{',
    '}': '\\}',
    '&': '\\&',
    '%': '\\%',
    '$': '\\$',
    '#': '\\#',
    '_': '\\_',
    '~': '\\textasciitilde{}',
    '^': '\\textasciicircum{}',
  })[character]!)
}

/**
 * An address in the `url` field, as it is: BibTeX and biblatex read the field verbatim (`\url{}` of the styles is verbatim as well), so `&`, `%` and `#` are not escaped, since the
 * backslash would stay in the address. What a field in braces cannot hold, braces and the backslash (and a space or a quote, which end an address), is percent-encoded.
 */
export function bibtexUrl(url: string): string {
  return url.replace(/[{}\\\s"]/g, character => `%${character.charCodeAt(0).toString(16).toUpperCase().padStart(2, '0')}`)
}

/** Letters and digits of a text, lower case, without the marks of an accent (`Météo` is `meteo`), as many words of it as `words` */
function slug(text: string, words: number): string {
  return text.normalize('NFKD').replace(/\p{M}/gu, '').replace(/[^A-Z0-9]+/gi, ' ').trim().toLowerCase().split(/\s+/).filter(Boolean).slice(0, words).join('_')
}

/** A short number that tells one address from another (FNV-1a, six hex digits): two entries of one provider and dataset must not share a key */
function shortHash(text: string): string {
  let hash = 0x811C9DC5
  for (let index = 0; index < text.length; index++) {
    hash ^= text.charCodeAt(index)
    hash = Math.imul(hash, 0x01000193) >>> 0
  }
  return hash.toString(16).padStart(8, '0').slice(0, 6)
}

/** A key for the entry: the provider and the dataset (a few words of each), the year and a number of the request's address, so that no two requests share one */
export function bibtexKey(author: string | null, title: string, retrieved: string, url: string): string {
  return [slug(author ?? 'wetterdienst', 3), slug(title.split(':')[0] ?? '', 3), retrieved.slice(0, 4), shortHash(url)].filter(Boolean).join('_')
}

/** The BibTeX entry of the data */
export function bibtexOf(input: BibtexInput): string {
  // an interpolation calculates, a summary takes the reading of the nearest station that has one: both are selected or calculated from the stations around the point
  const estimate = input.estimate ? 'Values selected or calculated by wetterdienst from the stations around the point, not measured at the point' : null
  const note = [input.credit, input.licence ? `Licence: ${input.licence.name}, ${input.licence.url}` : null, estimate]
    .filter((part): part is string => Boolean(part))
    .map(part => part.replace(/\.+$/, ''))
    .join('. ')
  const fields: [string, string][] = [
    ...(input.author ? [['author', `{${bibtexEscape(input.author)}}`] as [string, string]] : []),
    ['title', bibtexEscape(input.title)],
    ['howpublished', bibtexEscape(input.version ? `Retrieved with wetterdienst ${input.version}` : 'Retrieved with wetterdienst')],
    ['year', input.retrieved.slice(0, 4)],
    ['urldate', input.retrieved],
    ['url', bibtexUrl(input.url)],
    ...(note ? [['note', bibtexEscape(note)] as [string, string]] : []),
  ]
  const body = fields.map(([name, value]) => `  ${name} = {${value}}`).join(',\n')
  return `@misc{${bibtexKey(input.author, input.title, input.retrieved, input.url)},\n${body}\n}`
}
