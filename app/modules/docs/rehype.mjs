// What the parsed pages of the documentation need before the app renders them, for the parser of the pages (`nuxt.config.ts`) and the one of
// the search (`ids.ts`) alike: a rehype plugin, which works on the tree and leaves the Markdown, the `.md` and `llms.txt` as they are.

// elements that stand within a line of text
const INLINE = new Set(['a', 'abbr', 'b', 'br', 'code', 'del', 'em', 'i', 'img', 'kbd', 'mark', 's', 'small', 'span', 'strong', 'sub', 'sup', 'u'])
const CALLOUTS = new Set(['note', 'tip', 'warning', 'caution'])

const isLineBreak = node => node?.type === 'text' && /^\n+$/.test(node.value)
const isInline = node => node?.type === 'text' || (node?.type === 'element' && INLINE.has(node.tagName))

function visit(node) {
  // the line breaks of a code block are its own
  if (node.tagName === 'pre' || !node.children)
    return
  const children = node.children
  children.forEach((child, at) => {
    // Nuxt Content drops a text that is a line break and nothing else, which between two words of a line is the space between them
    // (`</code>\n<code>`, GH-5100)
    if (isLineBreak(child) && isInline(children[at - 1]) && isInline(children[at + 1]))
      child.value = ' '
    else
      visit(child)
  })
  if (CALLOUTS.has(node.tagName))
    keepParagraphs(children)
}

// Nuxt UI's callout takes the text of its paragraphs out of them, which runs one into the next (GH-5109): the ones after the first are
// blocks of their own, which it leaves as they are. What it takes out of the first loses every text that is a space and nothing else
// (between two words of code, GH-5100), so that one's text goes inside a `span`, which it leaves whole
function keepParagraphs(children) {
  const [first, ...rest] = children.filter(child => child.type === 'element' && child.tagName === 'p')
  if (!first)
    return
  first.children = [{ type: 'element', tagName: 'span', properties: {}, children: first.children }]
  for (const paragraph of rest)
    paragraph.tagName = 'div'
}

export default function rehypeDocs() {
  return visit
}
