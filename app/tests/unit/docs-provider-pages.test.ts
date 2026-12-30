import { describe, expect, it } from 'vitest'
import { metadataAnchors } from '../../modules/docs/build'
import { convertMyst } from '../../modules/docs/convert'

describe('a data page whose tables are generated', () => {
  it('leads the old metadata and parameters anchors to the datasets', () => {
    const source = '## datasets\n\n```{provider-dataset} a/b/daily/first\n```\n\n```{provider-dataset} a/b/daily/second\nx: >=0\n```\n'
    expect(metadataAnchors(source)).toEqual({ 'metadata': 'datasets', 'metadata-1': 'first', 'metadata-2': 'second', 'parameters': 'first', 'parameters-1': 'second' })
  })

  it('adds nothing to another page', () => {
    expect(metadataAnchors('## metadata\n')).toEqual({})
  })
})

describe('a name in a table of parameters', () => {
  it('may break after an underscore and nowhere else', () => {
    const text = '<!-- parameter-table -->\n\n| name |\n| --- |\n| {term}`a_b` |\n| {term}`c_d` |\n\n<!-- /parameter-table -->\n'
    const page = convertMyst(text, { file: 'x.md', routeOf: () => '/docs/x', target: 'mdc' })
    expect(page.body).toContain('| [a\\_<wbr>b](/docs/x#a_b) |')
    expect(page.body).toContain('| [c\\_<wbr>d](/docs/x#c_d) |')
  })
})
