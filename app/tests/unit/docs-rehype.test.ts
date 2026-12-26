import { describe, expect, it } from 'vitest'
import { parseBody } from '../../modules/docs/ids'
import { sectionsIn } from '../../modules/docs/search'

// The pages as the app reads them (`modules/docs/rehype.mjs`): what Nuxt Content and Nuxt UI would run together

/** The text of a parsed page, with nothing put between its elements */
async function textOf(markdown: string): Promise<string> {
  const walk = (node: { type: string, value?: string, children?: unknown[] }): string =>
    node.type === 'text' ? node.value! : (node.children ?? []).map(child => walk(child as never)).join('')
  return walk(await parseBody(markdown) as never)
}

describe('a line break between two words (GH-5100)', () => {
  it.each([
    ['two words of code', '(`dwd`\n`mosmix`)', '(dwd mosmix)'],
    ['two links', 'see [one](/docs/a)\n[two](/docs/b)', 'see one two'],
    ['code and emphasis', '`a`\n**b**\n_c_', 'a b c'],
    ['in a list item', '- `a`\n  `b`', 'a b'],
    ['in a link\'s own words', '[`a`\n`b`](/docs/a)', 'a b'],
  ])('is a space between %s', async (_, markdown, text) => {
    expect(await textOf(markdown)).toBe(text)
  })

  it('leaves a code block and the blocks of a page as they are', async () => {
    expect(await textOf('```\na\n```\n\n```\nb\n```')).toBe('a\nb\n')
    expect(await textOf('`a`\n\n`b`')).toBe('ab')
  })

  it('is one in the text the search has', async () => {
    const { lead } = sectionsIn(await parseBody('(`dwd`\n`mosmix`)'))
    expect(lead).toBe('(dwd mosmix)')
  })
})

describe('the paragraphs of a callout (GH-5109)', () => {
  it('are blocks of their own after the first', async () => {
    const body = await parseBody('::note\nOne.\n\nTwo.\n\nThree.\n::')
    expect(body.children![0]!.children!.map(child => child.tag)).toEqual(['p', 'div', 'div'])
  })

  it('keep the text of the first in an element of its own, a space between two words with it (GH-5100)', async () => {
    const body = await parseBody('::note\n`a`\n`b`\n::')
    const [span] = body.children![0]!.children![0]!.children!
    expect(span!.tag).toBe('span')
    expect(span!.children!.map(child => child.value ?? child.tag)).toEqual(['code', ' ', 'code'])
  })

  it('leaves a callout of one paragraph one, and the text outside callouts as it is', async () => {
    const body = await parseBody('::warning\nOne.\n::\n\nTwo.\n\nThree.')
    expect(body.children!.map(child => child.tag)).toEqual(['warning', 'p', 'p'])
    expect(body.children![0]!.children!.map(child => child.tag)).toEqual(['p'])
  })
})
