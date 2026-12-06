import type { Fence } from './lines'
import { closesFence, fenceOf, headingOf } from './lines'

// The id of a heading, as the page makes it (rehype-slug, which is github-slugger): lower case, everything that is no
// letter, number, `_`, `-` or space dropped, each space a `-`. The same rule makes the anchors the link check looks for,
// so that a link that passes the check is one that works in the page. A second heading of the same text gets `-1`, `-2`.

/** The id of one heading's text, before the number a repeated heading gets */
export function slug(text: string): string {
  return text.trim().toLowerCase().replace(/[^\p{L}\p{M}\p{N}\p{Pc} -]/gu, '').replace(/ /g, '-')
}

/** The text of a heading as it is read: no inline code ticks, no link syntax, no emphasis */
export function headingText(markdown: string): string {
  return markdown
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/`+([^`]*)`+/g, '$1')
    // emphasis with asterisks; an underscore is part of a name here (`wind_speed_mean`), not emphasis
    .replace(/\*{1,3}([^*]+)\*{1,3}/g, '$1')
    .replace(/<[^>]+>/g, '')
    .trim()
}

/** The ids of the headings of a page, in order, with the numbers a repeated one gets */
export function headingIds(markdown: string): string[] {
  const seen = new Map<string, number>()
  const ids: string[] = []
  let open: Fence | null = null
  for (const line of markdown.split('\n')) {
    const fence = fenceOf(line)
    if (open === null && fence) {
      open = fence
      continue
    }
    if (open !== null) {
      if (closesFence(line, open))
        open = null
      continue
    }
    const heading = headingOf(line)
    if (!heading)
      continue
    const base = slug(headingText(heading.text))
    const count = seen.get(base) ?? 0
    seen.set(base, count + 1)
    ids.push(count === 0 ? base : `${base}-${count}`)
  }
  return ids
}
