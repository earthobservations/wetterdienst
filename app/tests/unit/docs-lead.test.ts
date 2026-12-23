import { describe, expect, it } from 'vitest'
import { hasLead, LEAD_MAX } from '../../app/utils/docs-lead'

const body = (...value: unknown[]) => ({ type: 'minimark', value })

describe('the lead of a page of the documentation (GH-5029)', () => {
  it('is its first paragraph, with links, code and emphasis in it', () => {
    expect(hasLead(body(['p', {}, 'What is served, by ', ['a', { href: '/docs' }, 'whom'], ' and ', ['strong', {}, ['code', {}, 'how']], '.'], ['h2', {}, 'x']))).toBe(true)
  })

  it.each([
    ['a heading', ['h2', {}, 'Installation']],
    ['a list', ['ul', {}, ['li', {}, 'one']]],
    ['code', ['pre', { code: 'x' }, ['code', {}, 'x']]],
    ['a note', ['note', {}, ['p', {}, 'x']]],
    ['an image', ['p', {}, ['img', { src: '/a.svg' }]]],
    ['a linked image', ['p', {}, ['a', { href: '/x' }, ['img', { src: '/a.svg' }]]]],
    ['a sentence that leads into what follows', ['p', {}, 'Start it by invoking:']],
    ['a paragraph too long to be set large', ['p', {}, 'a'.repeat(LEAD_MAX + 1)]],
    ['an empty paragraph', ['p', {}, '  ']],
  ])('is none where the page opens with %s', (_what, first) => {
    expect(hasLead(body(first, ['p', {}, 'Then a paragraph.']))).toBe(false)
  })

  it('counts the words, not the whitespace of the source, up to the limit', () => {
    expect(hasLead(body(['p', {}, `${'a'.repeat(LEAD_MAX - 2)}\n\n  b`]))).toBe(true)
  })

  it('is none of a page without a body', () => {
    expect(hasLead(undefined)).toBe(false)
    expect(hasLead(body())).toBe(false)
  })
})
