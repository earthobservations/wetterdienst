import { describe, expect, it } from 'vitest'
import { metadataAnchors } from '../../modules/docs/build'

describe('a data page whose tables are generated', () => {
  it('leads the old metadata anchors to the datasets', () => {
    const source = '## datasets\n\n```{provider-dataset} a/b/daily/first\n```\n\n```{provider-dataset} a/b/daily/second\nx: >=0\n```\n'
    expect(metadataAnchors(source)).toEqual({ 'metadata': 'datasets', 'metadata-1': 'first', 'metadata-2': 'second' })
  })

  it('adds nothing to another page', () => {
    expect(metadataAnchors('## metadata\n')).toEqual({})
  })
})
