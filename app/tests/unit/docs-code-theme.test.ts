import type { CodeColours } from '../../shared/utils/docs-code-theme'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { createHighlighterCore } from 'shiki/core'
import { createJavaScriptRegexEngine } from 'shiki/engine/javascript'
import { describe, expect, it } from 'vitest'
import { DAY, DOCS_CODE_DAY, DOCS_CODE_NIGHT, NIGHT } from '../../shared/utils/docs-code-theme'

// WCAG 2.x relative luminance and contrast ratio of two #rrggbb colours
function luminance(hex: string) {
  const [r, g, b] = [1, 3, 5].map(i => Number.parseInt(hex.slice(i, i + 2), 16) / 255).map(c => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
}
function contrast(a: string, b: string) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi! + 0.05) / (lo! + 0.05)
}

const read = (path: string) => readFileSync(fileURLToPath(new URL(`../../${path}`, import.meta.url)), 'utf-8')
const css = read('app/assets/css/main.css')
const THEMES = [['light', DAY, DOCS_CODE_DAY], ['dark', NIGHT, DOCS_CODE_NIGHT]] as const

describe('the colours of the documentation\'s code blocks (GH-5029)', () => {
  it.each(THEMES)('have at least 4.5:1 on the ground, %s', (_mode, colours: CodeColours, theme) => {
    const used = theme.settings.map(rule => rule.settings.foreground)
    expect(used.length).toBeGreaterThan(5)
    for (const foreground of used)
      expect(contrast(foreground, colours.ground), foreground).toBeGreaterThanOrEqual(4.5)
  })

  it('lie on the page\'s own ground: white by day, the navy by night', () => {
    expect(DAY.ground).toBe('#ffffff')
    expect(css).toContain(`--color-ink-950: ${NIGHT.ground};`)
    expect(css).toMatch(/\.docs-prose pre \{[^}]*background-color: var\(--app-canvas\)/)
  })

  it('are all three of the themes Nuxt UI would set its own for', () => {
    expect(read('nuxt.config.ts')).toContain('theme: { default: DOCS_CODE_DAY, light: DOCS_CODE_DAY, dark: DOCS_CODE_NIGHT }')
  })

  // what a highlighter draws with the themes, not only what they list: a token of a grammar with a colour of its own would be one the themes do not name
  const SAMPLES = {
    python: 'from a import b\n# comment\nclass C(D):\n    """doc"""\n    def f(self, x: int = 1) -> None:\n        return print(f"{x!r}", None, True) if x != 2 else lambda: self.y\n@dec\nasync def g(): await h(k=[1.5])',
    // shell's own expansion, not a template string
    // eslint-disable-next-line no-template-curly-in-string
    bash: '# comment\npip install "wetterdienst[export]"\nif [ -n "$A" ]; then echo ${B:-x} | grep -c foo > out; fi\nwetterdienst values --provider=dwd',
    json: '{"a": 1, "b": [true, null, "c"]}',
    html: '<!-- c --><iframe src="x" width=10 loading="lazy">&amp;</iframe><style>a { color: red }</style>',
    ini: '; c\n[section]\nkey = value',
    yaml: '# c\nkey: value\nlist:\n  - 1\n  - "two"',
    xml: '<?xml version="1.0"?><a b="c"><!-- d -->e</a>',
    markdown: '# Heading\n\n**bold** _em_ `code` [link](http://x)\n\n> quote\n\n- item',
    sql: '-- c\nSELECT a, COUNT(*) FROM "t" WHERE b > 1 AND c = \'d\' GROUP BY a;',
    // the `js` fences of the JavaScript page
    // eslint-disable-next-line no-template-curly-in-string
    javascript: '// c\nimport a from "b"\nclass C extends D { #p = null }\nasync function get(url, n = 1) {\n  const r = await fetch(`${url}?q=${n}`)\n  if (!r.ok && r.status !== 429) throw new Error("x")\n  for (const line of r.body.split(/\\n/)) console.log(JSON.parse(line), true, undefined, 1.5)\n}',
  }

  it('cover every token the grammars of the documentation draw', async () => {
    const highlighter = await createHighlighterCore({
      engine: createJavaScriptRegexEngine(),
      themes: [DOCS_CODE_DAY, DOCS_CODE_NIGHT],
      langs: [
        import('shiki/langs/python.mjs'),
        import('shiki/langs/bash.mjs'),
        import('shiki/langs/json.mjs'),
        import('shiki/langs/html.mjs'),
        import('shiki/langs/ini.mjs'),
        import('shiki/langs/yaml.mjs'),
        import('shiki/langs/xml.mjs'),
        import('shiki/langs/markdown.mjs'),
        import('shiki/langs/sql.mjs'),
        import('shiki/langs/javascript.mjs'),
      ],
    })
    for (const [, colours, theme] of THEMES) {
      const seen = new Set<string>()
      for (const [lang, code] of Object.entries(SAMPLES)) {
        for (const token of highlighter.codeToTokensBase(code, { lang: lang as keyof typeof SAMPLES, theme: theme.name }).flat()) {
          if (!token.content.trim())
            continue
          expect(contrast(token.color!, colours.ground), `${lang}: ${token.content} ${token.color}`).toBeGreaterThanOrEqual(4.5)
          seen.add(token.color!.toLowerCase())
        }
      }
      // comments, keywords, strings, names and text are told apart
      expect([...seen].sort()).toEqual([colours.comment, colours.keyword, colours.string, colours.name, colours.text].sort())
    }
  })
})
