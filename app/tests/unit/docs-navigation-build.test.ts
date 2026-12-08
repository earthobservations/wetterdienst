import { describe, expect, it } from 'vitest'
import { buildNavigation } from '../../modules/docs/navigation'
import { entryTitle } from '../../modules/docs/tree'

// The groups of the sidebar from the toctrees' captions (GH-3419): the root's toctrees are the groups, a page's own toctree its children,
// a toctree entry's title the page's title there. Pure: the pages and their toctrees are handed to it.

const page = (title: string, ...toctrees: Array<{ caption?: string, section?: string, entries: string[] }>) => ({ title, toctrees: toctrees.map(toctree => ({ caption: toctree.caption ?? null, section: toctree.section ?? null, entries: toctree.entries })) })
const route = (file: string) => file === 'index.md' ? '/docs' : `/docs/${file.replace(/\.md$/, '').replace(/\/index$/, '')}`

const PAGES = new Map([
  ['index.md', page(
    'Overview',
    { caption: 'Get started', entries: ['usage/quickstart.md', 'Choose your surface <usage/index.md>'] },
    { caption: 'Reference', entries: ['usage/restapi.md', 'library/index.md'] },
    { caption: 'Data', entries: ['data/index.md'] },
  )],
  ['usage/quickstart.md', page('Quickstart')],
  ['usage/index.md', page('Usage')],
  ['usage/restapi.md', page('REST API')],
  ['library/index.md', page('Library', { entries: ['api.md'] }, { caption: 'Ignored below the root', entries: ['core.md'] })],
  ['library/api.md', page('API')],
  ['library/core.md', page('Core')],
  ['data/index.md', page('Data', { entries: ['overview.md', 'provider/index.md'] })],
  ['data/overview.md', page('Overview of the data')],
  ['data/provider/index.md', page('Providers', { entries: ['dwd/index.md'] })],
  ['data/provider/dwd/index.md', page('DWD', { entries: ['Observation <observation/index.md>'] })],
  ['data/provider/dwd/observation/index.md', page('Observation', { entries: ['daily.md'] })],
  ['data/provider/dwd/observation/daily.md', page('daily')],
])

describe('entryTitle', () => {
  it('is the title of a `Title <path>` entry, and null for a path', () => {
    expect(entryTitle('Choose your surface <usage/index.md>')).toBe('Choose your surface')
    expect(entryTitle('Observation <observation/index.md>')).toBe('Observation')
    expect(entryTitle('usage/index.md')).toBeNull()
    expect(entryTitle('<usage/index.md>')).toBeNull()
  })
})

describe('buildNavigation', () => {
  const { groups, problems } = buildNavigation(PAGES, route)

  it('makes a group of each captioned toctree of the root, in order, with the home first in the first', () => {
    expect(problems).toEqual([])
    expect(groups.map(group => group.caption)).toEqual(['Get started', 'Reference', 'Data'])
    expect(groups[0]!.children.map(node => [node.title, node.path])).toEqual([
      ['Overview', '/docs'],
      ['Quickstart', '/docs/usage/quickstart'],
      // the title of the toctree entry, not the page's own
      ['Choose your surface', '/docs/usage'],
    ])
  })

  it('makes the children of a page of its own toctree (the toctrees of a page together, captions below the root not shown), a group of a page with pages below it', () => {
    expect(groups[1]!.children).toEqual([
      { title: 'REST API', path: '/docs/usage/restapi' },
      { title: 'Library', path: '/docs/library', children: [{ title: 'API', path: '/docs/library/api' }, { title: 'Core', path: '/docs/library/core' }] },
    ])
  })

  it('makes the group of a caption that has one page with pages of its own that page first and what it names after it, down to a resolution', () => {
    const data = groups[2]!
    expect(data.children.map(node => node.title)).toEqual(['Data', 'Overview of the data', 'Providers'])
    expect(data.children[0]).toEqual({ title: 'Data', path: '/docs/data', own: true })
    const dwd = data.children[2]!.children![0]!
    expect(dwd).toMatchObject({ title: 'DWD', path: '/docs/data/provider/dwd' })
    expect(dwd.children).toEqual([{
      title: 'Observation',
      path: '/docs/data/provider/dwd/observation',
      children: [{ title: 'daily', path: '/docs/data/provider/dwd/observation/daily' }],
    }])
  })

  it('has every page once', () => {
    const paths: string[] = []
    const visit = (nodes: ReadonlyArray<{ path: string, children?: any[] }>) => nodes.forEach((node) => {
      paths.push(node.path)
      visit(node.children ?? [])
    })
    groups.forEach(group => visit(group.children))
    expect(paths.toSorted()).toEqual([...PAGES.keys()].map(route).toSorted())
  })

  it('says a page that a second toctree names, which stays where the first has it', () => {
    const pages = new Map(PAGES)
    pages.set('data/index.md', page('Data', { entries: ['overview.md', 'provider/index.md', '../usage/quickstart.md'] }))
    const result = buildNavigation(pages, route)
    expect(result.problems).toEqual(['data/index.md: usage/quickstart.md is named by a second toctree, so the navigation lists it where the first names it'])
    expect(JSON.stringify(result.groups).split('/docs/usage/quickstart').length - 1).toBe(1)
  })

  it('puts a page that no toctree names in a last group, and says a toctree of the root with no caption', () => {
    const pages = new Map(PAGES)
    pages.set('orphan.md', page('Orphan'))
    pages.set('index.md', page('Overview', { entries: ['usage/quickstart.md'] }))
    const result = buildNavigation(pages, route)
    expect(result.problems).toEqual(['index.md: a toctree of the root has no :caption:, which the navigation shows as the name of its group'])
    expect(result.groups.map(group => group.caption)).toEqual(['Overview', 'Not in a toctree'])
    expect(result.groups[1]!.children.map(node => node.path)).toContain('/docs/orphan')
  })

  it('leaves out a link to another site and an entry that is no page', () => {
    const pages = new Map(PAGES)
    pages.set('index.md', page('Overview', { caption: 'Get started', entries: ['GitHub <https://github.com>', 'gone.md', 'usage/quickstart.md'] }))
    const result = buildNavigation(pages, route)
    expect(result.groups[0]!.children.map(node => node.path)).toEqual(['/docs', '/docs/usage/quickstart'])
  })

  it('gives a group the section of its toctree and of the toctrees after it that name none, and the home a group of its own where there are sections', () => {
    const pages = new Map(PAGES)
    pages.set('index.md', {
      title: 'Overview',
      toctrees: [
        { caption: 'Tools', section: 'Web app', entries: ['usage/quickstart.md'] },
        { caption: 'The app', section: null, entries: ['usage/restapi.md'] },
        { caption: 'Reference', section: 'Library & API', entries: ['library/index.md'] },
        { caption: 'Data', section: 'Data', entries: ['data/index.md'] },
      ],
    })
    const result = buildNavigation(pages, route)
    expect(result.problems).toEqual([])
    // (the pages that no toctree of the fixture names are a last group, which has no section)
    expect(result.groups.slice(0, 5).map(group => [group.caption, group.section])).toEqual([
      ['Overview', undefined],
      ['Tools', 'Web app'],
      ['The app', 'Web app'],
      ['Reference', 'Library & API'],
      ['Data', 'Data'],
    ])
    expect(result.groups[0]!.children).toEqual([{ title: 'Overview', path: '/docs' }])
  })
})
