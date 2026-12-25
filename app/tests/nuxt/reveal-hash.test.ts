import { afterEach, describe, expect, it } from 'vitest'
import { revealAnchor } from '~/composables/useRevealHash'

describe('revealAnchor', () => {
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('opens every fold the anchored element is in, and none it is not in', () => {
    document.body.innerHTML = `
      <details id="other"><summary>other</summary></details>
      <details id="outer"><summary>outer</summary><details id="inner"><summary>inner</summary><h4 id="old-section">Old section</h4></details></details>`

    expect(revealAnchor('#old-section')).toBe(true)
    expect((document.getElementById('outer') as HTMLDetailsElement).open).toBe(true)
    expect((document.getElementById('inner') as HTMLDetailsElement).open).toBe(true)
    expect((document.getElementById('other') as HTMLDetailsElement).open).toBe(false)
  })
})
