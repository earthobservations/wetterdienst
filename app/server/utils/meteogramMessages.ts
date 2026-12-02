import type { MessageBranch } from '../../app/utils/message-lookup'
import type { Translate } from '../../app/utils/meteogram-units'
import type { LocaleCode } from '../../shared/utils/locales'
import { translatorOf } from '../../app/utils/message-lookup'
import { meteogram as cs } from '../../i18n/locales/cs.json'
import { meteogram as da } from '../../i18n/locales/da.json'
import { meteogram as deHh } from '../../i18n/locales/de-hh.json'
import { meteogram as de } from '../../i18n/locales/de.json'
import { meteogram as en } from '../../i18n/locales/en.json'
import { meteogram as es } from '../../i18n/locales/es.json'
import { meteogram as fr } from '../../i18n/locales/fr.json'
import { meteogram as it } from '../../i18n/locales/it.json'
import { meteogram as lb } from '../../i18n/locales/lb.json'
import { meteogram as nl } from '../../i18n/locales/nl.json'
import { meteogram as pl } from '../../i18n/locales/pl.json'
import { isLocaleCode } from '../../shared/utils/locales'

// The words of the forecast chart in the app's languages, for the image the server draws (`/meteogram.svg`, GH-4583): the `meteogram` branch
// of each catalogue, which is all the chart's model, its axes and its credits read. The server has no i18n of its own; the catalogues are in its
// bundle already, for the page's head (`seoHead.ts`), so the branches cost nothing more.

const CATALOGUES: Record<LocaleCode, MessageBranch> = { 'de': de, 'en': en, 'fr': fr, 'es': es, 'it': it, 'pl': pl, 'nl': nl, 'cs': cs, 'da': da, 'lb': lb, 'de-hh': deHh }

/** The language code of the app a query names, or undefined where it names none of them */
export function messageLanguage(value: string): LocaleCode | undefined {
  return isLocaleCode(value) ? value : undefined
}

/** The translation function of a language, English where the language has no such message (`app/utils/message-lookup.ts`) */
export function translatorFor(language: LocaleCode): Translate {
  return translatorOf('meteogram', CATALOGUES[language], CATALOGUES.en)
}
