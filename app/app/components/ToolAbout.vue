<script setup lang="ts">
import type { MDCNode, MDCRoot } from '@nuxtjs/mdc'
import type { IntroTool, ToolIntro } from '~/utils/tool-intros'
import { aboutImageOf, largestFile, srcsetOf } from '~/utils/about-images'
import { INTRO_DOCS, loadToolIntro, parseIntro } from '~/utils/tool-intros'

// What a tool's "About" shows (GH-4673): the intro of the tool in the reader's language (`i18n/about/<tool>.<language>.md`, GH-4672: a lead, an
// example with its link, and a few questions as a FAQ), a picture where one explains something, what the page adds (its sources), and the link to
// the tool's page in the documentation. It goes in the `about` slot of `PageHeader`, which says whether the panel is open: the text is fetched on
// the first opening, never for a page whose About stays closed.
//
// The Markdown is not put in the page as HTML. It is parsed by the parser of Nuxt Content (MDC) into a tree and rendered by Vue's own renderer with
// the app's prose components, which leave out a `<script>`, an `<iframe>` and the like, and Vue escapes the text: no `v-html`. The code of a
// file is shown as text, not highlighted (the highlighter is for the documentation).
const props = defineProps<{
  tool: IntroTool
  /** Whether the panel is open (the slot's prop of `PageHeader`) */
  open: boolean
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

const parsed = shallowRef<Parsed | null>(null)
const failed = ref(false)
const loadedFor = ref<string | null>(null)
let run = 0

/**
 * The tree with every code block made reachable by the keyboard: a block wider than its column scrolls sideways, and a box that scrolls has to be
 * focusable (WCAG 2.1.1) and, being focusable, has a name. The prose component of a block passes the attributes on to its `<pre>`.
 */
function scrollable<T extends MDCRoot | MDCNode>(node: T, label: string): T {
  const element = node as { type: string, tag?: string, props?: Record<string, unknown>, children?: MDCNode[] }
  const children = element.children?.map(child => scrollable(child, label))
  const props = element.type === 'element' && element.tag === 'pre' ? { ...element.props, 'tabindex': '0', 'role': 'group', 'aria-label': label } : element.props
  return { ...element, ...(children ? { children } : {}), ...(props ? { props } : {}) } as unknown as T
}

async function load() {
  const mine = ++run
  const language = locale.value
  failed.value = false
  try {
    const intro = parseIntro(await loadToolIntro(props.tool, language))
    const { parseMarkdown } = await import('@nuxtjs/mdc/runtime')
    // no table of contents, no heading taken for a title, no highlighter: the parts are paragraphs, lists, links and the odd code
    const parse = async (markdown: string) => scrollable((await parseMarkdown(markdown, { toc: false, contentHeading: false, highlight: false })).body, t('toolAbout.codeLabel'))
    const [lead, example, faq] = await Promise.all([
      parse(intro.lead),
      parse(intro.example.body),
      Promise.all(intro.questions.items.map(async item => ({ question: item.question, answer: await parse(item.answer) }))),
    ])
    if (mine !== run)
      return
    parsed.value = { intro, lead, example, faq }
    loadedFor.value = language
  }
  catch (error) {
    if (mine !== run)
      return
    console.error('the intro of the tool could not be read', error)
    failed.value = true
  }
}

// the first opening, and the reader's language changed while it is open (or changed while it was closed: it is read again at the next opening)
watch([() => props.open, locale], ([open, language]) => {
  if (open && loadedFor.value !== language)
    void load()
}, { immediate: true })

const image = computed(() => aboutImageOf(props.tool))
const imageFile = computed(() => image.value ? largestFile(image.value) : undefined)
const landscape = computed(() => Boolean(imageFile.value && imageFile.value.width > imageFile.value.height))
const resized = computed(() => Boolean(image.value?.modified && image.value.license !== 'Public domain'))
const licenseLabel = computed(() => image.value?.license === 'Public domain' ? t('toolAbout.publicDomain') : image.value?.license)
</script>

<template>
  <div class="tool-about" :data-tool="tool" :data-has-image="image ? '' : undefined" :data-landscape="landscape ? '' : undefined" :aria-busy="open && !parsed && !failed ? 'true' : undefined" data-testid="tool-about">
    <p v-if="open && !parsed && !failed" class="tool-about-note" role="status">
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
