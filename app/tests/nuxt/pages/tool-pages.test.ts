import { mountSuspended } from '@nuxt/test-utils/runtime'
import { describe, expect, it, onTestFinished, vi } from 'vitest'
import ExplorerPage from '~/pages/explorer.vue'
import HistoryPage from '~/pages/history.vue'
import KostraPage from '~/pages/kostra.vue'
import MapPage from '~/pages/map.vue'
import MeteogramPage from '~/pages/meteogram.vue'
import QueryPage from '~/pages/query.vue'
import RadarPage from '~/pages/radar.vue'
import StripesPage from '~/pages/stripes.vue'

// The page of a tool is a header and a place for the tool (GH-4668): the title, what it is for and the About panel with the intro of the tool are the server's,
// the tool itself is the browser's alone (`<ClientOnly>`, and a component of its own, `app/components/<Tool>Tool.vue`, which the tests of each tool mount). This holds the
// page: what the server sends for a crawler, and how the About panel opens.

const TOOLS = [
  { name: 'explorer', page: ExplorerPage, title: 'Explorer', about: 'About the explorer', intro: 'The Explorer finds weather stations on a map' },
  { name: 'forecast', page: MeteogramPage, title: 'Weather forecast', about: 'About the forecast', intro: 'the multi-day weather forecast of a station as a meteogram' },
  { name: 'stripes', page: StripesPage, title: 'Climate stripes', about: 'About climate stripes', intro: 'Climate stripes, also called warming stripes' },
  { name: 'history', page: HistoryPage, title: 'Station history', about: 'About station history', intro: 'what happened to a weather station over its life' },
  { name: 'map', page: MapPage, title: 'Station map', about: 'About the map', intro: undefined },
  { name: 'radar', page: RadarPage, title: 'Radar', about: 'About radar', intro: 'The Radar shows' },
  { name: 'kostra', page: KostraPage, title: 'Heavy rainfall', about: undefined, intro: 'Heavy rainfall gives the design rainfall of a point in Germany' },
  { name: 'query', page: QueryPage, title: undefined, about: undefined, intro: undefined },
] as const

/** The page with its tool left out: it is the browser's, and what is held here is the page */
async function mountPage(page: (typeof TOOLS)[number]['page']) {
  const wrapper = await mountSuspended(page, {
    attachTo: document.body,
    global: { stubs: { ExplorerTool: true, MeteogramTool: true, StripesTool: true, HistoryTool: true, MapTool: true, RadarTool: true, KostraTool: true, QueryTool: true } },
  })
  onTestFinished(() => wrapper.unmount())
  return wrapper
}

describe.each(TOOLS)('the page of the $name tool', (tool) => {
  it('has one h1, a place held for the tool until the browser has started it, and the intro of the tool in the page, closed', async () => {
    const wrapper = await mountPage(tool.page)

    expect(wrapper.findAll('h1')).toHaveLength(1)
    if (tool.title)
      expect(wrapper.get('h1').text()).toBe(tool.title)
    const panel = wrapper.get('[data-testid="page-about"]')
    // the intro is there for a page that is read and not run, and shut for a reader until the button opens it
    expect(panel.attributes('style')).toContain('display: none')
    await vi.waitFor(() => expect(panel.find('[data-testid="tool-about-lead"]').exists()).toBe(true))
    if (tool.intro)
      expect(panel.text()).toContain(tool.intro)
    expect(panel.find('[data-testid="tool-about-example"] a').exists()).toBe(true)
    expect(panel.findAll('[data-testid="tool-about-faq"] details').length).toBeGreaterThanOrEqual(3)
    expect(panel.get('[data-testid="tool-about-docs"]').attributes('href')).toMatch(/^\/docs\/web-app\//)
  })

  it('opens the panel with the button that names it, and shuts it again', async () => {
    const wrapper = await mountPage(tool.page)
    const button = wrapper.get('button[aria-expanded]')
    const panel = wrapper.get('[data-testid="page-about"]')

    expect(button.attributes('aria-expanded')).toBe('false')
    await button.trigger('click')
    expect(button.attributes('aria-expanded')).toBe('true')
    expect(panel.attributes('style') ?? '').not.toContain('display: none')
    expect(button.attributes('aria-controls')).toBe(panel.attributes('id'))
    await button.trigger('click')
    expect(panel.attributes('style')).toContain('display: none')
  })
})

describe('what a page adds to the intro of its tool', () => {
  it('is, for the Explorer, the link to the documentation of the web app, in the app (GH-3419)', async () => {
    const wrapper = await mountPage(ExplorerPage)
    const link = wrapper.get('[data-testid="docs-link"]')

    expect(link.attributes('href')).toBe('/docs/web-app/explorer')
    expect(link.attributes('target')).toBeUndefined()
    expect(link.text()).toBe('Explorer in the documentation')
  })

  it('is, for the Radar, the sources the About text names, which are DWD\'s page and the guide of the WMO', async () => {
    const wrapper = await mountPage(RadarPage)
    const about = wrapper.get('[data-testid="radar-sources"]')

    expect(about.text()).toContain('WMO-No. 8')
    expect(about.text()).toContain('Volume III, Chapter 7')
    expect(about.get('a').attributes('href')).toBe('https://www.dwd.de/EN/ourservices/radar_products/radar_products.html')
    await vi.waitFor(() => expect(wrapper.text()).toContain('The forecast is no weather model'))
    expect(wrapper.text()).toContain('(7.10.4.1, 7.10.4.2)')
  })

  it('is, for the Stripes, the method of the colours and of the bars and the table, in the questions and not under every chart (GH-4233)', async () => {
    const wrapper = await mountPage(StripesPage)
    await vi.waitFor(() => expect(wrapper.find('[data-testid="tool-about-faq"]').exists()).toBe(true))

    const answer = (question: string) => [...wrapper.findAll('details')].find(item => item.find('summary').text() === question)!.text()
    const method = answer('How are the colours chosen?')
    // the centre of the scale, its width, the 16 colours, Ed Hawkins' method, and why a year keeps its colour
    expect(method).toContain('The mean of 1971–2000 is the centre of the scale')
    expect(method).toContain('±2.6 standard deviations')
    expect(method).toContain('16 colours')
    expect(method).toContain('Ed Hawkins\' method')
    expect(method).toContain('a year keeps its colour whatever years are shown')
    expect(method).toContain('whole record')
    // the table's columns: the class (16 colours, 0.325 standard deviations, five groups) and the anomaly
    expect(method).toContain('the class names the 16 colours of the scale, one for each 0.325 standard deviations, in five groups')
    expect(method).toContain('The anomaly is the distance from the mean, in the unit of the value')
    const views = answer('What do the bars and the table show?')
    expect(views).toContain('Bars with scale')
    expect(views).toContain('Table lists every year')
    expect(views).toContain('CSV')
    // and the rules the years of GHCN daily are built by (GH-4078)
    const ghcn = answer('Which temperature do the stripes of GHCN daily use?')
    expect(ghcn).toContain('The temperature of a day is the midrange of its maximum and minimum, which is not a 24-hour mean')
    expect(ghcn).toContain('a constant bias cancels against the station\'s own reference')
    expect(ghcn).toContain('(TAVG)')
  })
})
