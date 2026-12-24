// The lead of a page of the documentation (GH-5029): its first paragraph, set larger and calmer. Only where the page opens
// with a paragraph of plain text that reads as an introduction. A page that opens with a heading, a list, a table, code, an
// image or a note has none, and neither has a paragraph too long to be set large, or one that ends with a colon and so
// belongs to what follows it. Decided from the page's tree, which the server and the browser have alike, so the text does
// not move when the app takes over.

/** A node of a page's body (`minimark`): text, or `[tag, attributes, ...children]` */
type Node = string | [string, Record<string, unknown>, ...unknown[]]

/** The most characters a lead has: about five lines of the measure at 19 px */
export const LEAD_MAX = 400

// what a paragraph of text holds; an image or a component is something else
const INLINE = new Set(['a', 'br', 'code', 'code-inline', 'em', 'kbd', 'span', 'strong', 'sub', 'sup'])

/** The words of the nodes, or null where one of them is not text */
function words(nodes: Node[]): string | null {
  let text = ''
  for (const node of nodes) {
    if (typeof node === 'string') {
      text += node
      continue
    }
    const [tag, , ...children] = node
    const inner = INLINE.has(tag) ? words(children as Node[]) : null
    if (inner === null)
      return null
    text += inner
  }
  return text
}

export function hasLead(body: unknown): boolean {
  const first = (body as { value?: Node[] } | null | undefined)?.value?.[0]
  if (!Array.isArray(first) || first[0] !== 'p')
    return false
  const text = words(first.slice(2) as Node[])?.replace(/\s+/g, ' ').trim()
  return !!text && text.length <= LEAD_MAX && !text.endsWith(':')
}

/** Whether a page's body has a part of this class (`::div{.docs-example}`, `modules/docs/convert.ts`) */
export function hasPart(body: unknown, part: string): boolean {
  const nodes = (body as { value?: Node[] } | null | undefined)?.value ?? []
  // the parser names the classes `className`, a list
  return nodes.some(node => Array.isArray(node) && node[0] === 'div' && [node[1]?.class, node[1]?.className].flat().includes(part))
}
