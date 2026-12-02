import type { Translate } from './meteogram-units'

/**
 * The words of one branch of a message catalogue (`meteogram` of `i18n/locales/en.json`) as a translation function, for code that has no vue-i18n: the app's server draws the
 * forecast as an image (`/meteogram.svg`, GH-4583) in the language of the request. The branch has no plural, link or list syntax, only `{name}` places, which
 * `tests/unit/meteogram-svg.test.ts` holds every message the chart reads to, and `tests/nuxt/components/MeteogramImage.test.ts` holds the answers to vue-i18n's own.
 */
export interface MessageBranch { [key: string]: string | MessageBranch }

function lookup(messages: MessageBranch, path: readonly string[]): string | undefined {
  let node: string | MessageBranch | undefined = messages
  for (const part of path) {
    if (typeof node !== 'object')
      return undefined
    node = Object.hasOwn(node, part) ? node[part] : undefined
  }
  return typeof node === 'string' ? node : undefined
}

/**
 * The translation function of a branch: a key such as `meteogram.chart.hoverRain` (the first part is the branch's name), the `{name}` of the message filled from the named
 * values (an empty string for one that is not given), and the `fallback` branch's message where the language has none. A key that no branch has, or that is of another
 * branch, is the key itself, as the page's i18n answers it.
 *
 * @param branch - The name of the branch, which keys begin with
 * @param messages - The branch in the language asked for
 * @param fallback - The branch in the language that fills the gaps (English)
 */
export function translatorOf(branch: string, messages: MessageBranch, fallback: MessageBranch): Translate {
  return (key, named = {}) => {
    const [root, ...path] = key.split('.')
    const message = root === branch ? (lookup(messages, path) ?? lookup(fallback, path)) : undefined
    return message === undefined ? key : message.replace(/\{(\w+)\}/g, (_, name: string) => String(named[name] ?? ''))
  }
}
