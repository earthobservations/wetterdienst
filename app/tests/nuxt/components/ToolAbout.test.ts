import { mountSuspended } from '@nuxt/test-utils/runtime'
import { parseMarkdown } from '@nuxtjs/mdc/runtime'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'
import { clearNuxtData } from '#app'
import { ToolAbout } from '#components'
import { aboutImageOf, srcsetOf } from '~/utils/about-images'
import { INTRO_DOCS, INTRO_TOOLS, loadToolIntro, parseIntro } from '~/utils/tool-intros'

// the loader is the real one, watched: what the panel asks for, and when
vi.mock('~/utils/tool-intros', async (importOriginal) => {
  const actual = await importOriginal<typeof import('~/utils/tool-intros')>()
  return { ...actual, loadToolIntro: vi.fn(actual.loadToolIntro) }
})

// The content of a tool's About panel (GH-4673): the intro in the reader's language, a picture where one explains something with the credit its
// licence asks for, the questions as a FAQ, and the link to the documentation. It is read when the panel is made, on the server for the page a crawler
// fetches (GH-4668), and rendered from the Markdown's tree by Vue (no HTML is put in the page).

const Harness = defineComponent({
  setup() {
    const { locale, setLocale } = useI18n()
    return { locale, setLocale }
  },
  render: () => h('div'),
})
async function setLanguage(language: string) {
  const harness = await mountSuspended(Harness)
  const vm = harness.vm as unknown as { locale: string, setLocale: (language: string) => Promise<void> }
  // a language of the app has its catalog loaded; one it does not know is the composer's locale alone, which falls back to English
  if (language === 'xx')
    vm.locale = language
  else
    await vm.setLocale(language)
  await nextTick()
  harness.unmount()
}
afterEach(async () => {
  await setLanguage('en')
})

async function mountAbout(props: { tool: (typeof INTRO_TOOLS)[number] }) {
  const wrapper = await mountSuspended(ToolAbout, { props, attachTo: document.body })
  onTestFinished(() => wrapper.unmount())
  return wrapper
}
const lead = (wrapper: Awaited<ReturnType<typeof mountAbout>>) => wrapper.find('[data-testid="tool-about-lead"]')
const loaded = (wrapper: Awaited<ReturnType<typeof mountAbout>>) => vi.waitFor(() => expect(lead(wrapper).exists()).toBe(true))

describe('the panel as it is made', () => {
  it('reads the intro of its tool in the language of the page, once, with nothing to open', async () => {
    vi.mocked(loadToolIntro).mockClear()
    const wrapper = await mountAbout({ tool: 'explorer' })
    await loaded(wrapper)
    expect(loadToolIntro).toHaveBeenCalledExactlyOnceWith('explorer', 'en')
    expect(wrapper.attributes('aria-busy')).toBeUndefined()
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="tool-about-docs"]').attributes('href')).toBe('/docs/web-app/explorer')
  })

  it('says that it is on its way until the intro is there', async () => {
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    // the intro is not there until the test lets it come
    vi.mocked(loadToolIntro).mockImplementationOnce(async (tool, language) => {
      await held
      return (await vi.importActual<typeof import('~/utils/tool-intros')>('~/utils/tool-intros')).loadToolIntro(tool, language)
    })
    clearNuxtData()
    const wrapper = await mountSuspended(ToolAbout, { props: { tool: 'stripes' }, attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    expect(wrapper.find('[role="status"]').text()).toBe('Loading …')
    expect(wrapper.attributes('aria-busy')).toBe('true')
    expect(lead(wrapper).exists()).toBe(false)

    release()
    await loaded(wrapper)
    expect(wrapper.attributes('aria-busy')).toBeUndefined()
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
  })
})

describe('the intro in the panel', () => {
  it('shows the lead, the example with its link and the questions as a FAQ that is closed', async () => {
    const wrapper = await mountAbout({ tool: 'explorer' })
    await loaded(wrapper)
    expect(lead(wrapper).text()).toContain('The Explorer finds weather stations on a map')
    const example = wrapper.get('[data-testid="tool-about-example"]')
    expect(example.get('h2').text()).toBe('Example')
    expect(example.get('a').attributes('href')).toContain('/explorer?provider=dwd&network=observation')
    const faq = wrapper.get('[data-testid="tool-about-faq"]')
    expect(faq.get('h2').text()).toBe('Questions')
    const items = faq.findAll('details')
    expect(items.map(item => item.get('summary').text())).toEqual(parseIntro(await loadToolIntro('explorer', 'en')).questions.items.map(item => item.question))
    expect(items.length).toBeGreaterThanOrEqual(3)
    expect(items.some(item => item.attributes('open') !== undefined)).toBe(false)
    // the answer is in the question's own element, with its link
    expect(items[0]!.text()).toContain('Interpolation estimates the values of a point')
    expect(items[0]!.find('a').attributes('href')).toBe('/docs/usage/interpolation')
  })

  it('is in the language of the reader', async () => {
    await setLanguage('de')
    const wrapper = await mountAbout({ tool: 'explorer' })
    await loaded(wrapper)
    expect(lead(wrapper).text()).toContain('Der Explorer findet Wetterstationen auf einer Karte')
    expect(wrapper.get('[data-testid="tool-about-example"] h2').text()).toBe('Beispiel')
    expect(wrapper.get('[data-testid="tool-about-faq"] h2').text()).toBe('Fragen')
    expect(wrapper.get('[data-testid="tool-about-docs"]').text()).toBe('Mehr in der Dokumentation')
  })

  it('is read again when the language changes', async () => {
    const wrapper = await mountAbout({ tool: 'radar' })
    await loaded(wrapper)
    expect(lead(wrapper).text()).toContain('The Radar shows')
    await setLanguage('fr')
    await vi.waitFor(() => expect(lead(wrapper).text()).toContain('Le Radar montre'))
  })

  it('is the English one for a language that has none', async () => {
    await setLanguage('xx')
    const wrapper = await mountAbout({ tool: 'history' })
    await loaded(wrapper)
    expect(lead(wrapper).text()).toContain('The History shows what happened to a weather station')
  })

  it('has every tool linked to its own page of the documentation', async () => {
    for (const tool of INTRO_TOOLS) {
      const wrapper = await mountAbout({ tool })
      expect(wrapper.get('[data-testid="tool-about-docs"]').attributes('href'), tool).toBe(INTRO_DOCS[tool])
      expect(INTRO_DOCS[tool]).toMatch(/^\/docs\/web-app\/[a-z-]+$/)
    }
  })

  it('adds no landmark to the page by opening: its parts are headings and groups, not regions', async () => {
    const wrapper = await mountAbout({ tool: 'radar' })
    await loaded(wrapper)
    expect(wrapper.findAll('section, [role="region"], [role="complementary"], nav, aside')).toHaveLength(0)
    expect(wrapper.findAll('h2').map(heading => heading.text())).toEqual(['Example', 'Questions'])
  })

  it('has a code block that the keyboard reaches and that has a name, since it scrolls sideways', async () => {
    const wrapper = await mountAbout({ tool: 'query' })
    await loaded(wrapper)
    const block = wrapper.get('[data-testid="tool-about-example"] pre')
    expect(block.attributes('tabindex')).toBe('0')
    expect(block.attributes('role')).toBe('group')
    expect(block.attributes('aria-label')).toBe('Code example')
    expect(block.text()).toContain('SELECT year(w.timestamp)')
  })

  it('has what the page adds, in the panel, whether the intro is there or not', async () => {
    const wrapper = await mountSuspended(ToolAbout, { props: { tool: 'kostra' }, slots: { default: () => h('p', { 'data-testid': 'extra' }, 'Source and method:') }, attachTo: document.body })
    onTestFinished(() => wrapper.unmount())
    expect(wrapper.get('[data-testid="extra"]').text()).toBe('Source and method:')
  })
})

describe('the picture of a tool', () => {
  const WITH = INTRO_TOOLS.filter(tool => aboutImageOf(tool))
  const WITHOUT = INTRO_TOOLS.filter(tool => !aboutImageOf(tool))

  it('is for the tools whose subject it shows: the Explorer, the Radar, the Heavy rainfall and the History', () => {
    expect(WITH).toEqual(['explorer', 'radar', 'history', 'kostra'])
  })

  it.each(WITH)('has, for %s, the author, the licence as a link to its terms and the page of the file under it', async (tool) => {
    const wrapper = await mountAbout({ tool })
    await loaded(wrapper)
    const image = aboutImageOf(tool)!
    const credit = wrapper.get('[data-testid="tool-about-credit"]')
    expect(credit.text()).toContain(image.author)
    const links = credit.findAll('a')
    expect(links.map(link => link.attributes('href'))).toEqual([image.licenseUrl, image.commons])
    expect(links[1]!.text()).toBe('Wikimedia Commons')
    // a click takes the reader there; the page itself asks nobody for anything
    for (const link of links) {
      expect(link.attributes('target')).toBe('_blank')
      expect(link.attributes('rel')).toBe('noopener noreferrer')
    }
    expect(links[0]!.text()).toBe(image.license === 'Public domain' ? 'Public domain' : image.license)
    // a licence that asks for a note of changes has it: the files are resized and re-encoded copies; a public domain file asks for nothing
    expect(credit.text().includes('resized'), tool).toBe(image.license !== 'Public domain')
    expect(image.modified).toBe(true)
  })

  it.each(WITH)('has, for %s, a file of the app itself, sized, lazy and with a text for it', async (tool) => {
    const wrapper = await mountAbout({ tool })
    await loaded(wrapper)
    const image = aboutImageOf(tool)!
    const img = wrapper.get('figure img')
    expect(img.attributes('src')).toMatch(/^\/about\/[a-z]+-\d+\.webp$/)
    expect(img.attributes('srcset')).toBe(srcsetOf(image))
    expect(image.files.length).toBeGreaterThanOrEqual(2)
    // no layout shift: the size of the largest file is the box
    expect(Number(img.attributes('width'))).toBeGreaterThan(0)
    expect(Number(img.attributes('height'))).toBeGreaterThan(0)
    expect(img.attributes('loading')).toBe('lazy')
    expect(img.attributes('decoding')).toBe('async')
    expect(img.attributes('alt')!.length).toBeGreaterThan(20)
    expect(wrapper.get('figcaption .tool-about-caption').text().length).toBeGreaterThan(20)
  })

  it.each(WITHOUT)('is left out for %s, which has no picture and no credit', async (tool) => {
    const wrapper = await mountAbout({ tool })
    await loaded(wrapper)
    expect(wrapper.find('figure').exists()).toBe(false)
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('[data-testid="tool-about-credit"]').exists()).toBe(false)
  })

  it('has the alt text and the caption in the language of the reader', async () => {
    await setLanguage('de')
    const wrapper = await mountAbout({ tool: 'explorer' })
    await loaded(wrapper)
    expect(wrapper.get('figure img').attributes('alt')).toContain('Wetterhütte')
    expect(wrapper.get('figure figcaption').text()).toContain('Stevenson-Hütte')
    expect(wrapper.get('[data-testid="tool-about-credit"] a').text()).toBe('Gemeinfrei')
  })
})

// Markdown is not put in the page as HTML: it is a tree that Vue renders with the app's prose components. What the tree may hold is held here, for every file
// of every language, so that a file with a tag or a component in it (`<script>`, `<iframe>`, `::alert`, `:icon{}`) is found by this test and not by a reader.
describe('the files', () => {
  // a fenced block carries its text, language and meta as properties of the `pre`, and the parser marks its `code`; nothing else is a property
  const ALLOWED = new Set(['p', 'a', 'strong', 'em', 'code', 'pre', 'ul', 'ol', 'li', 'span', 'br', 'blockquote', 'pre[code]', 'pre[language]', 'pre[meta]', 'code[__ignoreMap]'])
  const LANGUAGES = ['cs', 'da', 'de', 'de-hh', 'en', 'es', 'fr', 'it', 'lb', 'nl', 'pl']
  const tags = (node: unknown, found = new Set<string>()): Set<string> => {
    const value = node as { type?: string, tag?: string, children?: unknown[], props?: Record<string, unknown> }
    if (value.type === 'element') {
      found.add(value.tag!)
      for (const [name, attribute] of Object.entries(value.props ?? {})) {
        // a link is the one attribute a file may set, and only to a route of the app (one slash, not `//host`) or to a page on the web by https: the tree is
        // checked, so a reference-style link or an autolink (`<javascript:...>`) is held to it as an inline one is
        if (name === 'href') {
          if (typeof attribute !== 'string' || !/^\/(?!\/)|^https:\/\//.test(attribute))
            found.add(`${value.tag}[href=${String(attribute)}]`)
        }
        // a class is the parser's own naming of a block (`language-sql`), never a word a file can use to pick up the app's styles
        else if (name === 'className' || name === 'class') {
          const classes = Array.isArray(attribute) ? attribute.join(' ') : String(attribute)
          if (!/^(?:language-[a-z]+ ?)*$/.test(classes))
            found.add(`${value.tag}[class=${classes}]`)
        }
        else {
          found.add(`${value.tag}[${name}]`)
        }
      }
    }
    for (const child of value.children ?? [])
      tags(child, found)
    return found
  }

  it.each(INTRO_TOOLS)('%s has in every language nothing in its parts but paragraphs, lists, links, emphasis and code', async (tool) => {
    for (const language of LANGUAGES) {
      const intro = parseIntro(await loadToolIntro(tool, language))
      const parts = [intro.lead, intro.example.body, ...intro.questions.items.map(item => item.answer)]
      for (const markdown of parts) {
        const { body } = await parseMarkdown(markdown, { toc: false, contentHeading: false, highlight: false })
        expect([...tags(body)].filter(tag => !ALLOWED.has(tag)), `${tool} in ${language}`).toEqual([])
      }
      // and the links go to a route of the app or to a page of the web with its scheme
      expect(`${intro.lead}${intro.example.body}${intro.questions.items.map(item => item.answer).join('')}`, `${tool} in ${language}`).not.toMatch(/\]\((?!\/|https:\/\/)/)
    }
  }, 30_000)
})
