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

/** An address in the `url` field: `%`, `#` and `&` are written with a backslash, as a bibliography style that sets it with `\url` reads it */
export function bibtexUrl(url: string): string {
  return url.replace(/[%#&]/g, '\\$&')
}

/** A key for the entry: letters, digits and underscores of the provider and the dataset, and the year */
export function bibtexKey(author: string | null, title: string, retrieved: string): string {
  const words = `${author ?? 'wetterdienst'} ${title}`.normalize('NFKD').replace(/[^\w ]+/g, ' ').trim().split(/\s+/).slice(0, 4)
  return `${words.join('_').toLowerCase()}_${retrieved.slice(0, 4)}`
}

/** The BibTeX entry of the data */
export function bibtexOf(input: BibtexInput): string {
  const note = [input.credit, input.licence ? `Licence: ${input.licence.name}, ${input.licence.url}` : null].filter(Boolean).join('. ')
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
  return `@misc{${bibtexKey(input.author, input.title, input.retrieved)},\n${body}\n}`
}
