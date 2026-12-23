import { describe, expect, it } from 'vitest'
import { arrivesAtAnotherPage } from '../../app/utils/docs-focus'

// Where the focus goes in the documentation (GH-4653). The behaviour in a browser is `tests/e2e/docs-focus.spec.ts`.

const START = { path: '/', matched: [] }
const at = (path: string) => ({ path, matched: [{}] })

describe('arrivesAtAnotherPage', () => {
  it('is true for a path that changes, within the documentation or from another page of the app', () => {
    expect(arrivesAtAnotherPage(at('/docs'), at('/docs/usage/quickstart'))).toBe(true)
    expect(arrivesAtAnotherPage(at('/docs/usage/quickstart'), at('/docs/usage/concepts'))).toBe(true)
    expect(arrivesAtAnotherPage(at('/about'), at('/docs'))).toBe(true)
  })

  it('is false for the first load of a page, whose start location has matched no route', () => {
    expect(arrivesAtAnotherPage(START, at('/docs/usage/quickstart'))).toBe(false)
    expect(arrivesAtAnotherPage(START, at('/docs'))).toBe(false)
  })

  it('is false for another anchor of the same page, with or without a trailing slash', () => {
    expect(arrivesAtAnotherPage(at('/docs/usage/restapi'), at('/docs/usage/restapi'))).toBe(false)
    expect(arrivesAtAnotherPage(at('/docs/usage/restapi/'), at('/docs/usage/restapi'))).toBe(false)
    expect(arrivesAtAnotherPage(at('/docs'), at('/docs/'))).toBe(false)
  })
})
