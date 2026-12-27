<script setup lang="ts">
// A code block of the documentation (GH-4709): Nuxt UI's own, with the label of its copy button in English. The button's label is a string of Nuxt UI, which
// follows the language of the page around the documentation (`app.vue`), while the page (`pages/docs/[...slug].vue`) is English and says so (`lang="en"`):
// a screen reader would read a German label in English. Nuxt UI 4.13 passes on only the props of a button from the `copy` option of its code block (an
// `aria-label` there is dropped), and reads its locale through a composable that the first component to ask shares with all, so a locale given to this
// block alone is not heard in the browser: the block draws its copy button itself, placed as Nuxt UI places its own (`prose/pre` of its theme).
// The documentation has no catalogue of its own, so the words are here.
// A recorded output is a table drawn with characters: its lines do not wrap, and a box that scrolls sideways for it takes the focus, with a name (WCAG 2.1.1).
// In a shell sample each word of a line is held together, so that it breaks between the words (`app/utils/docs-shell-words.ts`, GH-5104).
import type { VNode } from 'vue'
import type { ShellPiece } from '~/utils/docs-shell-words'
import { useClipboard, useResizeObserver } from '@vueuse/core'

defineOptions({ inheritAttrs: false })
const slots = defineSlots<{ default?: () => VNode[] }>()
const appConfig = useAppConfig()
const { copy, copied } = useClipboard()
const copyLabel = 'Copy code to clipboard'
const root = useTemplateRef<HTMLElement>('root')
function copyCode() {
  void copy(root.value?.querySelector('pre')?.textContent ?? '')
}

const attrs = useAttrs()
const isOutput = computed(() => attrs.filename === 'Output')

// set on the `pre` itself: what `ProsePre` is given, it puts on its own wrapper too, which would be a second stop of the keyboard
const REACHABLE = { 'tabindex': '0', 'role': 'group', 'aria-label': 'Output' }
function measure() {
  const pre = root.value?.querySelector('pre')
  if (!isOutput.value || !pre)
    return
  const scrolls = pre.scrollWidth > pre.clientWidth + 1
  for (const [name, value] of Object.entries(REACHABLE)) {
    if (scrolls)
      pre.setAttribute(name, value)
    else
      pre.removeAttribute(name)
  }
}
// the box changes with the window, the text in it with the arrival of the font
useResizeObserver(() => isOutput.value ? [root.value, root.value?.querySelector('code')] : [], measure)
onMounted(() => {
  measure()
  void document.fonts?.ready.then(measure)
})

/** The children of a node of the rendered Markdown: an array, or the slot a renderer passes them in */
function childrenOf(node: VNode): VNode[] {
  const children = node.children
  if (Array.isArray(children))
    return children as VNode[]
  return (children as { default?: () => VNode[] } | null)?.default?.() ?? []
}

function textOf(node: VNode): string {
  return typeof node.children === 'string' ? node.children : childrenOf(node).map(textOf).join('')
}

/** A part of a word, which wraps only where it is wider than its line by itself (large text) */
function shellPart(pieces: ShellPiece[], colour: (piece: ShellPiece) => VNode): VNode {
  const length = pieces.reduce((sum, piece) => sum + piece.text.length, 0)
  return h('span', { class: ['docs-nowrap', `docs-part-${length}`] }, pieces.map(colour))
}

/** A line of the highlighter with its words held together: each piece keeps the colour of the element it comes from */
function shellLine(line: VNode): VNode {
  const spans = childrenOf(line)
  const colour = ({ text, from }: ShellPiece) => h('span', spans[from]!.props ?? {}, text)
  const tokens = shellTokens(spans.map((span, from) => ({ text: textOf(span), from })))
  return h('span', line.props ?? {}, tokens.flatMap(token => 'space' in token
    ? token.space.map(colour)
    : [h('span', { class: ['docs-word', token.length > LONGEST_SHELL_WORD ? 'docs-word-wraps' : `docs-word-${token.length}`] }, token.word.flatMap((part, index) => [
        ...(index ? [h('span', { class: 'docs-break' })] : []),
        // the line's indentation stands before the part it is in front of, so that a word that wraps may break after it
        ...(part[0]!.text.trim() ? [] : [colour(part[0]!)]),
        shellPart(part.slice(part[0]!.text.trim() ? 0 : 1), colour),
      ]))]))
}

/** The block's content, a shell sample's lines word by word: the `code` element and what stands between its lines stay as they are */
function content(): VNode[] {
  const nodes = slots.default?.() ?? []
  if (attrs.language !== 'bash')
    return nodes
  return nodes.map(node => node.type === 'code'
    ? h('code', node.props ?? {}, childrenOf(node).map(line => String(line.props?.class ?? '').split(' ').includes('line') ? shellLine(line) : line))
    : node)
}
</script>

<template>
  <div ref="root" class="docs-code group relative isolate" :class="{ 'docs-output': isOutput }">
    <UButton
      :icon="copied ? appConfig.ui.icons.copyCheck : appConfig.ui.icons.copy"
      color="neutral"
      variant="outline"
      size="sm"
      :aria-label="copyLabel"
      class="docs-copy absolute top-[9px] end-[9px] z-10 transition"
      data-print="hide"
      @click="copyCode"
    />
    <ProsePre v-bind="$attrs" :copy="false">
      <component :is="content" />
    </ProsePre>
  </div>
</template>
