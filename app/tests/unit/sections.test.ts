import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { EXTERNAL, inSection, MAP_TOOL, PROJECT, REFERENCE, REFERENCE_MENU, sectionOf, SECTIONS, TOOLS } from '../../app/utils/sections'
import { barKeys, DEFAULT_TOOL_ORDER, menuKeys } from '../../app/utils/tab-bar'

// The places of the app as the navigation shows them (GH-3518): one list for the header, the tab bar, the menu sheet,
// the search, the footer and the head of each page.

const APP = join(__dirname, '..', '..')
const en = JSON.parse(readFileSync(join(APP, 'i18n', 'locales', 'en.json'), 'utf8'))
const message = (key: string) => key.split('.').reduce<any>((node, part) => node?.[part], en)

describe('the sections', () => {
  it('are the ten tools, each with a tile of its own', () => {
    expect(TOOLS.map(tool => tool.to)).toEqual(['/meteogram', '/explorer', '/stripes', '/radar', '/climate', '/compare', '/history', '/map', '/kostra', '/query'])
    expect(new Set(TOOLS.map(tool => tool.tile)).size).toBe(10)
    // the map's is the violet one (GH-3650), the radar's (GH-3788) the logo's navy and the heavy rainfall's (GH-4500) a green of its own
    expect(MAP_TOOL).toBe(TOOLS[7])
    expect(MAP_TOOL.tile).toBe('map')
    expect(TOOLS[3]!.tile).toBe('navy')
    expect(TOOLS[8]!.key).toBe('kostra')
    expect(TOOLS[8]!.tile).toBe('lime')
    // and the query's (GH-4554) a rose
    expect(TOOLS[9]!.key).toBe('query')
    expect(TOOLS[9]!.tile).toBe('rose')
    // the climate of a place (GH-4791) follows the Radar, in a brown of its own, and the comparison (GH-5366) follows it, in an orchid
    expect(TOOLS[4]!.key).toBe('climate')
    expect(TOOLS[4]!.tile).toBe('earth')
    expect(TOOLS[5]!.key).toBe('compare')
    expect(TOOLS[5]!.tile).toBe('orchid')
  })

  it('are in the tab bar of the narrow layout as the reader chose, with Forecast, Explorer, Stripes and the Radar as the default, the climate, Compare, History, the map, the heavy rainfall and the query in the Menu', () => {
    // ten tools and the Menu are eleven items, more than a tab bar holds (GH-3650); which four is a choice (GH-3846)
    expect(barKeys(DEFAULT_TOOL_ORDER)).toEqual(['forecast', 'explorer', 'stripes', 'radar'])
    expect(menuKeys(DEFAULT_TOOL_ORDER)).toEqual(['climate', 'compare', 'history', 'map', 'kostra', 'query'])
    // every tool is one or the other, so that none is lost from the narrow layout
    expect([...barKeys(DEFAULT_TOOL_ORDER), ...menuKeys(DEFAULT_TOOL_ORDER)].sort()).toEqual(TOOLS.map(tool => tool.key).sort())
  })

  it('are each a page of the app', () => {
    for (const section of SECTIONS) {
      // `/providers` is a folder with an index, and the documentation (`/docs`, GH-3419) a folder of one page for every path
      const page = section.to === '/providers' ? 'providers/index' : section.to === '/docs' ? 'docs/[...slug]' : section.to.slice(1)
      expect(readFileSync(join(APP, 'app', 'pages', `${page}.vue`), 'utf8').length, section.to).toBeGreaterThan(0)
    }
  })

  it('has the documentation as a page of the app in the project\'s group, and Read the Docs nowhere (GH-3419)', () => {
    const docs = PROJECT.find(section => section.key === 'docs')!
    expect(docs.to).toBe('/docs')
    expect(docs.group).toBe('project')
    expect(docs.label).toBe('common.documentation')
    expect(typeof message(docs.description!)).toBe('string')
    // it is a section, so it is marked as the page it is on, a page of the documentation included
    expect(sectionOf('/docs')).toBe(docs)
    expect(sectionOf('/docs/usage/restapi')).toBe(docs)
    // and no longer one of the places elsewhere
    expect(EXTERNAL.map(link => link.key)).toEqual(['github', 'pypi'])
    expect(JSON.stringify([SECTIONS, EXTERNAL])).not.toContain('readthedocs')
  })

  it('list the documentation under Reference as well as under the project, once each, with an icon of its own (GH-4672)', () => {
    const docs = PROJECT.find(section => section.key === 'docs')!
    expect(docs.alsoIn).toEqual(['reference'])
    // the list of the header's Reference and of the Menu's reference part: the reference group, then the documentation, which is no entry of the group
    expect(REFERENCE_MENU.map(section => section.key)).toEqual(['providers', 'glossary', 'measurement', 'methods', 'api', 'docs'])
    expect(REFERENCE_MENU.filter(section => section === docs)).toHaveLength(1)
    expect(REFERENCE.includes(docs)).toBe(false)
    expect(SECTIONS.filter(section => section.key === 'docs')).toHaveLength(1)
    // no other section lists itself elsewhere, and no two sections share an icon (the Glossary's book was the documentation's)
    expect(SECTIONS.filter(section => section.alsoIn).map(section => section.key)).toEqual(['docs'])
    const icons = SECTIONS.map(section => section.icon)
    expect(new Set(icons).size).toBe(icons.length)
    expect(docs.icon).toBe('i-ph-books')
  })

  it('name themselves and say what they are for in the catalog', () => {
    for (const section of [...SECTIONS, ...EXTERNAL]) {
      expect(typeof message(section.label), section.label).toBe('string')
      if ('description' in section && section.description)
        expect(typeof message(section.description), section.description).toBe('string')
    }
    for (const group of ['tools', 'reference', 'project'])
      expect(typeof message(`shell.${group}`)).toBe('string')
  })

  it('are told by their path, a page below one included', () => {
    expect(sectionOf('/providers/dwd')).toBe(REFERENCE[0])
    expect(sectionOf('/meteogram')).toBe(TOOLS[0])
    expect(sectionOf('/settings')).toBe(PROJECT.find(section => section.key === 'settings'))
    expect(sectionOf('/')).toBeUndefined()
    expect(sectionOf('/impressum')).toBeUndefined()
    // a path that only starts with the same letters is not the section
    expect(inSection({ to: '/api' }, '/apiary')).toBe(false)
  })

  it('send to an outside place only over https', () => {
    for (const link of EXTERNAL)
      expect(link.to).toMatch(/^https:\/\//)
  })
})
