// The colours of the documentation's code blocks (GH-5029). Nuxt UI sets Material's pale themes for Nuxt Content (`light`,
// `default` and `dark`), most of whose tokens are 2.1 to 2.7:1 on a light ground; the three keys are all set in nuxt.config.ts,
// so that none of them comes back. Every colour here is at least 4.5:1 on the ground of its theme (WCAG 1.4.3), which
// `tests/unit/docs-code-theme.test.ts` holds: comments are grey, keywords red, strings and numbers blue, names of functions,
// classes and keys violet, and the rest is the text colour.

/** The colours of one theme: the ground the code lies on, its text, and the four hues of the tokens */
export interface CodeColours {
  ground: string
  text: string
  comment: string
  keyword: string
  string: string
  name: string
}

/** On the white page of light mode */
export const DAY: CodeColours = { ground: '#ffffff', text: '#0b1a33', comment: '#5a677b', keyword: '#a50f15', string: '#0a5a8c', name: '#5b3aa6' }
/** On the navy of dark mode */
export const NIGHT: CodeColours = { ground: '#0b1a33', text: '#ffffff', comment: '#9da9bc', keyword: '#ff9d8a', string: '#9ad4ff', name: '#c9b6ff' }

function codeTheme(name: string, type: 'light' | 'dark', colours: CodeColours) {
  const rule = (foreground: string, scope: string[]) => ({ scope, settings: { foreground } })
  return {
    name,
    type,
    colors: { 'editor.background': colours.ground, 'editor.foreground': colours.text },
    settings: [
      { settings: { background: colours.ground, foreground: colours.text } },
      rule(colours.comment, ['comment', 'punctuation.definition.comment', 'string.comment', 'markup.quote']),
      rule(colours.keyword, ['keyword', 'storage', 'markup.deleted', 'invalid']),
      rule(colours.text, ['keyword.operator', 'storage.modifier.lambda']),
      rule(colours.string, ['string', 'constant', 'support.constant', 'markup.inline.raw', 'markup.inserted', 'punctuation.definition.string']),
      rule(colours.name, [
        'entity.name',
        'support.function',
        'support.class',
        'support.type',
        'entity.other.attribute-name',
        'entity.other.inherited-class',
        'meta.function-call.generic',
        'variable.function',
        'support.type.property-name',
        'markup.heading',
      ]),
      rule(colours.text, ['variable', 'variable.parameter', 'meta.embedded', 'source.embedded']),
    ],
  }
}

export const DOCS_CODE_DAY = codeTheme('wetterdienst-day', 'light', DAY)
export const DOCS_CODE_NIGHT = codeTheme('wetterdienst-night', 'dark', NIGHT)
