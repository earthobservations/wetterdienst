<script setup lang="ts">
import type { MDCNode, MDCRoot } from '@nuxtjs/mdc'
import type { IntroTool, ToolIntro } from '~/utils/tool-intros'
import { aboutImageOf, largestFile, srcsetOf } from '~/utils/about-images'
import { INTRO_DOCS, loadToolIntro, localizeIntroLink, parseIntro } from '~/utils/tool-intros'

// What a tool's "About" shows (GH-4673): the intro of the tool in the reader's language (`i18n/about/<tool>.<language>.md`, GH-4672: a lead, an
// example with its link, and a few questions as a FAQ), a picture where one explains something, what the page adds (its sources), and the link to
// the tool's page in the documentation. It goes in the `about` slot of `PageHeader`, which has the panel in the page whether it is open or not.
//
// The text is the server's (GH-4668): it is read and parsed where the page is rendered, so that a crawler, which opens no panel, reads it in the
// HTML, and the browser takes the parsed text from the page's payload and fetches nothing at the opening. The server parses each intro once per
// language and keeps it. A language changed in the browser is read there, as the parts of the app that are the browser's are.
//
// The Markdown is not put in the page as HTML. It is parsed by the parser of Nuxt Content (MDC) into a tree and rendered by Vue's own renderer with
// the app's prose components, which leave out a `<script>`, an `<iframe>` and the like, and Vue escapes the text: no `v-html`. The code of a
// file is shown as text, not highlighted (the highlighter is for the documentation).
const props = defineProps<{
  tool: IntroTool
}>()

const { t, locale } = useI18n()

/** An intro with each of its Markdown parts parsed: the tree MDC renders */
interface Parsed {
  intro: ToolIntro
  lead: MDCRoot
  example: MDCRoot
  /** Each question with its answer parsed */
  faq: Array<{ question: string, answer: MDCRoot }>
}

/**
 * The tree with every code block made reachable by the keyboard: a block wider than its column scrolls sideways, and a box that scrolls has to be
 * focusable (WCAG 2.1.1) and, being focusable, has a name. The prose component of a block passes the attributes on to its `<pre>`.
 */
function scrollable<T extends MDCRoot | MDCNode>(node: T, label: string, language: string): T {
  const element = node as { type: string, tag?: string, props?: Record<string, unknown>, children?: MDCNode[] }
  const children = element.children?.map(child => scrollable(child, label, language))
  let props = element.type === 'element' && element.tag === 'pre' ? { ...element.props, 'tabindex': '0', 'role': 'group', 'aria-label': label } : element.props
  // a link to a page of the app goes to the page in the language of the intro (GH-4669): the files write the routes alone, the same in every language
  if (element.type === 'element' && element.tag === 'a' && typeof element.props?.href === 'string')
    props = { ...element.props, href: localizeIntroLink(element.props.href, language) }
  return { ...element, ...(children ? { children } : {}), ...(props ? { props } : {}) } as unknown as T
}

async function parseIntroOf(tool: IntroTool, language: string, codeLabel: string): Promise<Parsed> {
  const intro = parseIntro(await loadToolIntro(tool, language))
  const { parseMarkdown } = await import('@nuxtjs/mdc/runtime')
  // no table of contents, no heading taken for a title, no highlighter: the parts are paragraphs, lists, links and the odd code
  const parse = async (markdown: string) => scrollable((await parseMarkdown(markdown, { toc: false, contentHeading: false, highlight: false })).body, codeLabel, language)
  const [lead, example, faq] = await Promise.all([
    parse(intro.lead),
    parse(intro.example.body),
    Promise.all(intro.questions.items.map(async item => ({ question: item.question, answer: await parse(item.answer) }))),
  ])
  return { intro, lead, example, faq }
}

// each intro is parsed once per language and kept by the server for the next request
const load = (tool: IntroTool, language: string, codeLabel: string) => memoOnServer(`tool-about:${tool}:${language}:${codeLabel}`, () => parseIntroOf(tool, language, codeLabel))

// keyed by the tool and the language: a language changed is read again, and what the server read is the payload's, not asked for twice
const { data: parsed, error, status, refresh } = useAsyncData(
  () => `tool-about:${props.tool}:${locale.value}`,
  () => load(props.tool, locale.value, t('toolAbout.codeLabel')).catch((reason: unknown) => {
    // where it happened: on the server, the line is in the server's log, and the page says the intro could not be loaded
    console.error('the intro of the tool could not be read', reason)
    throw reason
  }),
)
// an intro that the server could not read is asked for again by the browser (the page's payload carries the failure)
onMounted(() => {
  if (error.value)
    void refresh()
})
const failed = computed(() => Boolean(error.value))
const loading = computed(() => status.value === 'pending' && !parsed.value)

const image = computed(() => aboutImageOf(props.tool))
const imageFile = computed(() => image.value ? largestFile(image.value) : undefined)
const landscape = computed(() => Boolean(imageFile.value && imageFile.value.width > imageFile.value.height))
const resized = computed(() => Boolean(image.value?.modified && image.value.license !== 'Public domain'))
const licenseLabel = computed(() => image.value?.license === 'Public domain' ? t('toolAbout.publicDomain') : image.value?.license)
</script>

<template>
  <div class="tool-about" :data-tool="tool" :data-has-image="image ? '' : undefined" :data-landscape="landscape ? '' : undefined" :aria-busy="loading ? 'true' : undefined" data-testid="tool-about">
    <p v-if="loading" class="tool-about-note" role="status">
      {{ t('common.loading') }}
    </p>
    <p v-else-if="failed" class="tool-about-note" role="alert" data-testid="tool-about-failed">
      {{ t('toolAbout.failed') }}
    </p>

    <template v-if="parsed">
      <div class="tool-about-text">
        <MDCRenderer :body="parsed.lead" class="tool-about-prose" data-testid="tool-about-lead" />
        <div class="tool-about-example" data-testid="tool-about-example">
          <h2 class="tool-about-heading">
            {{ parsed.intro.example.heading }}
          </h2>
          <MDCRenderer :body="parsed.example" class="tool-about-prose" />
        </div>
      </div>

      <figure v-if="image && imageFile" class="tool-about-figure" data-testid="tool-about-figure">
        <img
          :src="imageFile.src"
          :srcset="srcsetOf(image)"
          :sizes="landscape ? '24rem' : '16rem'"
          :width="imageFile.width"
          :height="imageFile.height"
          :alt="t(`toolAbout.images.${tool}.alt`)"
          loading="lazy"
          decoding="async"
        >
        <!-- what the licence asks to be shown: the author, the licence (its terms linked) and the source (the file's page) -->
        <figcaption data-testid="tool-about-credit">
          <span class="tool-about-caption">{{ t(`toolAbout.images.${tool}.caption`) }}</span>
          <span class="tool-about-credit">
            {{ image.author }},
            <a :href="image.licenseUrl" target="_blank" rel="noopener noreferrer">{{ licenseLabel }}</a>,
            <!-- a licence that asks for a note of the changes (CC BY-SA): the files are resized and re-encoded copies -->
            <template v-if="resized">
              {{ t('toolAbout.resized') }},
            </template>
            <a :href="image.commons" target="_blank" rel="noopener noreferrer">{{ t('toolAbout.commons') }}</a>
          </span>
        </figcaption>
      </figure>

      <div class="tool-about-faq" data-testid="tool-about-faq">
        <h2 class="tool-about-heading">
          {{ parsed.intro.questions.heading }}
        </h2>
        <div class="tool-about-questions">
          <details v-for="item in parsed.faq" :key="item.question" class="tool-about-question">
            <summary>{{ item.question }}</summary>
            <MDCRenderer :body="item.answer" class="tool-about-prose" />
          </details>
        </div>
      </div>
    </template>

    <div v-if="$slots.default" class="tool-about-extra">
      <slot />
    </div>

    <p class="tool-about-more">
      <NuxtLink :to="INTRO_DOCS[tool]" data-testid="tool-about-docs">
        {{ t('toolAbout.more') }}
      </NuxtLink>
    </p>
  </div>
</template>
