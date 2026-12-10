<script setup lang="ts">
import type { Completion, CompletionContext, CompletionResult } from '@codemirror/autocomplete'
import type { CompletionModel, Suggestions } from '~/utils/query-completion'
import { acceptCompletion, autocompletion, closeBrackets, closeBracketsKeymap, completionKeymap, startCompletion } from '@codemirror/autocomplete'
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands'
import { keywordCompletionSource, PostgreSQL, sql } from '@codemirror/lang-sql'
import { HighlightStyle, syntaxHighlighting, syntaxTree } from '@codemirror/language'
import { EditorState, Prec } from '@codemirror/state'
import { Decoration, drawSelection, EditorView, highlightActiveLine, keymap, lineNumbers, MatchDecorator, placeholder as placeholderExtension, ViewPlugin } from '@codemirror/view'
import { tags } from '@lezer/highlight'
import { listEntry, suggest, VALUE_VALID_FOR } from '~/utils/query-completion'
import { TABLE_NAME } from '~/utils/query-highlight'

// The SQL editor of the Query page (GH-4554): CodeMirror 6 with `@codemirror/lang-sql`, which gives the colours and the words of SQL,
// and the page's own suggestions (`utils/query-completion.ts`: the providers, networks, tables, parameters with their units, columns
// and station names), which it asks for at the cursor and which are tested without an editor. It is the one editor of the app: the
// query panel of the Explorer is a plain text field.
//
// It is made for the keyboard as well as for the pointer: the field is a text box with a name and a description, Ctrl+Enter or
// Cmd+Enter runs the query, Ctrl+Space opens the suggestions, Escape closes them. Tab accepts an open suggestion, else indents (Shift+Tab outdents), as it
// does in a code editor (GH-4664); the keyboard still never gets stuck in the editor (WCAG 2.1.2): CodeMirror's tab-focus mode, which
// is switched on for two seconds by an Escape with no suggestion open (also one that collapses a selection), lets the next Tab move on to the next
// control. Escape with a suggestion open closes it and nothing more; a second Escape and then Tab leaves. The colours are the page's tokens, so the editor follows the
// light and the dark scheme and keeps the contrast of the rest of the page.

const props = defineProps<{
  modelValue: string
  model: CompletionModel
  label: string
  /** The id of the text that tells how to use it */
  describedBy?: string
  placeholder?: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string]
  'run': []
  'plan': []
  /** The networks whose datasets or stations the suggestions at the cursor lack: the page reads them and the suggestions are asked for again; `explicit` where the reader asked for the suggestions (Ctrl+Space) */
  'need': [needs: Suggestions['needs'], explicit: boolean]
}>()

const host = ref<HTMLElement | null>(null)
let view: EditorView | null = null

const TYPES: Record<Suggestion['kind'], string> = {
  provider: 'namespace',
  network: 'namespace',
  resolution: 'namespace',
  table: 'class',
  column: 'property',
  parameter: 'variable',
  station: 'text',
}
type Suggestion = Suggestions['options'][number]

/**
 * When the Ctrl+Space key last asked, taken by the `complete` it starts (CodeMirror runs it a few milliseconds after the key): the reader asking.
 * `context.explicit` is no telling, since CodeMirror keeps it for every later asking of an open list (a quote that ends what is typed of a
 * value, the page's own `suggestAgain`); and the ask is a moment, not until the next `complete`, so that a key whose list was closed before the source ran does not make a keystroke much later one
 */
let askedAt = Number.NEGATIVE_INFINITY
const ASKED_FOR_MS = 500

function complete(context: CompletionContext): CompletionResult | null {
  const byReader = performance.now() - askedAt < ASKED_FOR_MS
  askedAt = Number.NEGATIVE_INFINITY
  const text = context.state.doc.toString()
  const found = suggest(text, context.pos, props.model)
  if (!found)
    return null
  if (found.needs.coverage.length || found.needs.stations.length)
    emit('need', found.needs, byReader)
  // only what a word of the text, a table or a quote is being typed for: not after a space or a closing bracket
  if (!context.explicit && !found.options.length)
    return null
  return {
    from: found.from,
    options: found.options.map((option): Completion => ({
      ...listEntry(option),
      type: TYPES[option.kind],
      detail: option.detail,
      info: option.info,
      boost: option.kind === 'table' || option.kind === 'parameter' ? 1 : 0,
    })),
    // a value with an apostrophe is written with it doubled, which stays within the list as it is typed
    validFor: VALUE_VALID_FOR,
  }
}

const keywords = keywordCompletionSource(PostgreSQL, true)
function words(context: CompletionContext): CompletionResult | Promise<CompletionResult | null> | null {
  const found = suggest(context.state.doc.toString(), context.pos, props.model)
  return found?.exclusive ? null : keywords(context)
}

// The colours are tokens of the page (main.css, Nuxt UI's `--ui-*`), so the editor follows the scheme; each syntax colour is at least
// 4.5:1 on the field's background in both
const theme = EditorView.theme({
  '&': {
    backgroundColor: 'var(--ui-bg)',
    color: 'var(--ui-text-highlighted)',
    fontSize: '0.9375rem',
  },
  '.cm-content': {
    fontFamily: 'var(--font-mono)',
    padding: '0.625rem 0',
    caretColor: 'var(--ui-text-highlighted)',
  },
  '.cm-line': { padding: '0 0.75rem' },
  '&.cm-focused': { outline: 'none' },
  '.cm-scroller': { fontFamily: 'var(--font-mono)', lineHeight: '1.55', minHeight: '11rem', maxHeight: '28rem', overflow: 'auto' },
  '.cm-gutters': { backgroundColor: 'var(--ui-bg)', color: 'var(--ui-text-dimmed)', border: 'none', paddingLeft: '0.25rem' },
  '.cm-activeLine': { backgroundColor: 'color-mix(in srgb, var(--ui-primary) 7%, transparent)' },
  '.cm-activeLineGutter': { backgroundColor: 'transparent', color: 'var(--ui-text-toned)' },
  '.cm-cursor': { borderLeftColor: 'var(--ui-text-highlighted)' },
  '.cm-selectionBackground, &.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground': { backgroundColor: 'color-mix(in srgb, var(--ui-primary) 25%, transparent)' },
  '.cm-placeholder': { color: 'var(--ui-text-muted)' },
  '.cm-table-name, .cm-table-name *': { color: 'var(--query-function)', fontWeight: '400', fontStyle: 'normal' },
  '.cm-tooltip': {
    backgroundColor: 'var(--ui-bg-elevated)',
    color: 'var(--ui-text)',
    border: '1px solid var(--ui-border-accented)',
    borderRadius: '0.5rem',
    boxShadow: '0 12px 32px -10px rgb(11 26 51 / 0.35)',
  },
  // the list is rounded and clipped by itself: the tooltip holds the words about the selected entry beside it (`.cm-completionInfo`), which a clip of the tooltip hides
  '.cm-tooltip.cm-tooltip-autocomplete > ul': { fontFamily: 'var(--font-mono)', maxHeight: '16rem', borderRadius: '0.5rem', overflow: 'auto' },
  '.cm-tooltip.cm-tooltip-autocomplete > ul > li': { padding: '0.25rem 0.625rem', color: 'var(--ui-text)' },
  '.cm-tooltip-autocomplete ul li[aria-selected]': { backgroundColor: 'var(--ui-bg-accented)', color: 'var(--ui-text-highlighted)' },
  '.cm-completionDetail': { color: 'var(--ui-text-muted)', fontStyle: 'normal', marginLeft: '0.75rem', fontFamily: 'var(--font-sans)' },
  '.cm-completionMatchedText': { textDecoration: 'none', fontWeight: '700', color: 'var(--ui-text-highlighted)' },
  '.cm-completionInfo': { border: '1px solid var(--ui-border-accented)', borderRadius: '0.5rem', fontFamily: 'var(--font-sans)', color: 'var(--ui-text)', padding: '0.5rem 0.75rem', maxWidth: '22rem', backgroundColor: 'var(--ui-bg-elevated)' },
})

const highlight = HighlightStyle.define([
  { tag: tags.keyword, color: 'var(--query-keyword)', fontWeight: '700' },
  { tag: [tags.string, tags.special(tags.string)], color: 'var(--query-string)' },
  { tag: [tags.number, tags.bool, tags.null], color: 'var(--query-number)' },
  { tag: [tags.comment, tags.lineComment, tags.blockComment], color: 'var(--ui-text-muted)', fontStyle: 'italic' },
  { tag: [tags.typeName, tags.standard(tags.name)], color: 'var(--query-function)' },
  { tag: tags.operator, color: 'var(--ui-text-toned)' },
])

// the whole name of a table, `wetterdienst.dwd.observation.10_minutes.precipitation`, in one colour over what the SQL grammar makes of it,
// except in a string, a comment or a quoted name, where it is no name
const NOT_A_NAME = new Set(['String', 'LineComment', 'BlockComment', 'QuotedIdentifier', 'SpecialVar'])
const tableName = Decoration.mark({ class: 'cm-table-name' })
const tableNames = new MatchDecorator({
  regexp: TABLE_NAME,
  decorate: (add, from, to, _match, view) => {
    if (!NOT_A_NAME.has(syntaxTree(view.state).resolveInner(from, 1).name))
      add(from, to, tableName)
  },
})
const tableNameMarks = ViewPlugin.fromClass(class {
  decorations = Decoration.none

  constructor(view: EditorView) {
    this.decorations = tableNames.createDeco(view)
  }

  update(update: import('@codemirror/view').ViewUpdate) {
    this.decorations = tableNames.updateDeco(update, this.decorations)
  }
}, { decorations: plugin => plugin.decorations })

function create(parent: HTMLElement) {
  view = new EditorView({
    parent,
    state: EditorState.create({
      doc: props.modelValue,
      extensions: [
        theme,
        syntaxHighlighting(highlight),
        tableNameMarks,
        sql({ dialect: PostgreSQL, upperCaseKeywords: true }),
        lineNumbers(),
        history(),
        drawSelection(),
        highlightActiveLine(),
        closeBrackets(),
        EditorView.lineWrapping,
        props.placeholder ? placeholderExtension(props.placeholder) : [],
        // Ctrl+Space is the reader's asking, which the editor's own binding of it (added by `autocompletion`, ahead of the page's keys) would not tell
        Prec.highest(keymap.of([{
          key: 'Ctrl-Space',
          run: (editor) => {
            askedAt = performance.now()
            const started = startCompletion(editor)
            if (!started)
              askedAt = Number.NEGATIVE_INFINITY
            return started
          },
        }])),
        autocompletion({ override: [complete, words], activateOnTyping: true, icons: false, closeOnBlur: true }),
        // the keys of the page come first, then the editor's; Tab accepts a suggestion where one is open (it is no key of the list's own),
        // else indents, and in the tab-focus mode (after Escape) it is not ours at all
        Prec.highest(keymap.of([
          {
            key: 'Mod-Enter',
            run: () => {
              emit('run')
              return true
            },
          },
          {
            key: 'Mod-Shift-Enter',
            run: () => {
              emit('plan')
              return true
            },
          },
          // Escape that is not an open suggestion's (the list has closed it by now, or none was open) arms the tab-focus mode itself and
          // goes on: the view arms it only for an Escape no binding handled, and `simplifySelection` (Escape with a selection) is one,
          // so with a selection Escape, then Tab, would not have left the editor
          {
            key: 'Escape',
            run: (editor) => {
              editor.setTabFocusMode(2000)
              return false
            },
          },
        ])),
        keymap.of([...closeBracketsKeymap, ...defaultKeymap, ...historyKeymap, ...completionKeymap, { key: 'Tab', run: acceptCompletion }, indentWithTab]),
        EditorView.contentAttributes.of({
          'aria-label': props.label,
          'aria-multiline': 'true',
          'spellcheck': 'false',
          'autocapitalize': 'off',
          'autocorrect': 'off',
          ...(props.describedBy ? { 'aria-describedby': props.describedBy } : {}),
        }),
        EditorView.updateListener.of((update) => {
          if (update.docChanged)
            emit('update:modelValue', update.state.doc.toString())
        }),
      ],
    }),
  })
}

onMounted(() => {
  if (host.value)
    create(host.value)
})

onBeforeUnmount(() => {
  view?.destroy()
  view = null
})

// a text set from outside (an example, a table put into the query) replaces the document
watch(() => props.modelValue, (value) => {
  if (view && value !== view.state.doc.toString())
    view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: value } })
})

defineExpose({
  focus: () => view?.focus(),
  /** Puts text at the cursor (or over the selection) and leaves the cursor after it */
  insert(text: string) {
    if (!view)
      return
    const { from, to } = view.state.selection.main
    view.dispatch({ changes: { from, to, insert: text }, selection: { anchor: from + text.length }, scrollIntoView: true })
    view.focus()
  },
  /** Asks for the suggestions at the cursor again, once what they were missing has been read */
  suggestAgain() {
    if (view && view.hasFocus)
      startCompletion(view)
  },
})
</script>

<template>
  <div ref="host" class="query-editor" data-testid="query-editor" />
</template>

<style>
.query-editor {
  --query-keyword: var(--color-brand-700);
  --query-string: #8a3d12;
  --query-number: #0b6b5e;
  --query-function: #6d28d9;
  min-width: 0;
}
.dark .query-editor {
  --query-keyword: var(--color-brand-300);
  --query-string: #f0a878;
  --query-number: #5fd6c4;
  --query-function: #c4b5fd;
}
.query-editor .cm-editor.cm-focused {
  outline: 2px solid var(--app-focus-ring, var(--ui-primary));
  outline-offset: -2px;
}
@media (forced-colors: active) {
  .query-editor .cm-editor.cm-focused {
    outline-color: Highlight;
  }
}
</style>
