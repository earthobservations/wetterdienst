// Fetches every URL of a server's sitemap the way Googlebot does (its user agent, no script run) and says what a crawler that reads the HTML
// finds in it (GH-4667): the status, the number of visible words, the `<title>`, the canonical link, the number of `hreflang` links, the
// structured data and the image of the link preview. For the check of a build and of a deployed instance, which a test cannot be:
//
//   node scripts/check-seo.mjs http://127.0.0.1:4000
//
// The addresses in the sitemap are those of the instance's `NUXT_PUBLIC_SITE_URL` (the hosted one by default); each is fetched from the base
// URL given, by its path, so a server on a local port is checked as it is. It fails (exit code 1) on an answer that is not 200, a page with no
// canonical link, a canonical link with a query string or a fragment, one whose origin and path are not those of the sitemap's entry, structured data
// that is not JSON, a sitemap that lists a URL twice or with a query string, and a page out of the index (`/settings`, `/de/settings`, `/widget`)
// whose title is the home page's (GH-4777). A page of fewer than 300 words is a warning only: the server renders the content pages (GH-4668), and a tool is the
// browser's alone, so that the words of a tool's page are those around it.
import process from 'node:process'

const GOOGLEBOT = 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)'
const WORD_THRESHOLD = 300
const CONCURRENCY = 8
const TIMEOUT_MS = 30_000

const base = (process.argv[2] ?? '').replace(/\/+$/, '')
if (!/^https?:\/\/[^/]+$/.test(base)) {
  process.stderr.write('usage: node scripts/check-seo.mjs <base URL, e.g. http://127.0.0.1:4000>\n')
  process.exit(2)
}

async function get(url) {
  const response = await fetch(url, { headers: { 'user-agent': GOOGLEBOT }, redirect: 'manual', signal: AbortSignal.timeout(TIMEOUT_MS) })
  return { status: response.status, text: await response.text() }
}

const ENTITIES = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': '\'', '&apos;': '\'', '&nbsp;': ' ' }

/** The words a reader of the HTML as it is served has: the body without scripts, styles and tags, so the `<noscript>` text counts, markup does not */
function visibleWords(html) {
  const body = /<body\b[^>]*>([\s\S]*)<\/body>/i.exec(html)?.[1] ?? html
  const text = body
    .replace(/<(script|style|template)\b[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&(?:amp|lt|gt|quot|#39|apos|nbsp);/g, entity => ENTITIES[entity])
  return text.split(/\s+/).filter(word => /[\p{L}\p{N}]/u.test(word)).length
}

/** The value of an attribute of a tag text */
function attribute(tag, name) {
  return new RegExp(`\\s${name}=(?:"([^"]*)"|'([^']*)')`, 'i').exec(tag)?.slice(1).find(value => value !== undefined)
}

function tagsOf(html, name) {
  return [...html.matchAll(new RegExp(`<${name}(?=[\\s>])[^>]*>`, 'gi'))].map(match => match[0])
}

/** The text of an attribute value as it stands in HTML: its entities read */
function decode(text) {
  return text.replace(/&(?:amp|lt|gt|quot|#39|apos|nbsp);/g, entity => ENTITIES[entity])
}

function inspect(html, expected) {
  const problems = []
  const title = decode(/<title>([\s\S]*?)<\/title>/i.exec(html)?.[1] ?? '').trim()
  const links = tagsOf(html, 'link')
  const canonicals = links.filter(tag => attribute(tag, 'rel')?.toLowerCase() === 'canonical').map(tag => attribute(tag, 'href'))
  const hreflang = links.filter(tag => attribute(tag, 'rel')?.toLowerCase() === 'alternate' && attribute(tag, 'hreflang') !== undefined).length
  if (canonicals.length === 0) {
    problems.push('no canonical link')
  }
  else {
    for (const canonical of canonicals) {
      let url
      try {
        url = new URL(decode(canonical ?? ''))
      }
      catch {
        problems.push(`canonical is no URL: ${canonical}`)
        continue
      }
      if (url.search || url.hash)
        problems.push(`canonical has a query string or a fragment: ${canonical}`)
      else if (`${url.origin}${url.pathname}` !== `${expected.origin}${expected.pathname}`)
        problems.push(`canonical is not the address of the sitemap's entry (${expected.origin}${expected.pathname}): ${canonical}`)
    }
    if (canonicals.length > 1)
      problems.push(`${canonicals.length} canonical links`)
  }
  const blocks = [...html.matchAll(/<script\s[^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/gi)].map(match => match[1])
  for (const block of blocks) {
    try {
      JSON.parse(block)
    }
    catch (error) {
      problems.push(`structured data is not JSON: ${error.message}`)
    }
  }
  const image = tagsOf(html, 'meta').find(tag => attribute(tag, 'property') === 'og:image')
  return { title, canonical: canonicals[0] ?? '', hreflang, jsonLd: blocks.length, image: attribute(image ?? '', 'content') ?? '', words: visibleWords(html), problems }
}

const sitemap = await get(`${base}/sitemap.xml`)
if (sitemap.status !== 200) {
  process.stderr.write(`sitemap.xml answered ${sitemap.status}\n`)
  process.exit(1)
}
const locs = [...sitemap.text.matchAll(/<loc>([^<]+)<\/loc>/g)].map(match => match[1].replaceAll('&amp;', '&'))
const failures = []
const warnings = []
if (new Set(locs).size !== locs.length)
  failures.push(`sitemap: ${locs.length - new Set(locs).size} URL(s) listed twice`)
for (const loc of locs.filter(loc => /[?#]/.test(loc)))
  failures.push(`sitemap: ${loc} has a query string or a fragment`)
// (a page that has a URL for each language lists its alternates after the date, GH-4669)
const lastmods = [...sitemap.text.matchAll(/<url><loc>[^<]+<\/loc><lastmod>([^<]+)<\/lastmod>(?:<xhtml:link [^>]*\/>)*<\/url>/g)].length
process.stdout.write(`sitemap: ${locs.length} URLs, ${lastmods} with lastmod\n`)
process.stdout.write('status\twords\threflang\tld+json\tog:image\tpath\ttitle\tcanonical\n')

const results = Array.from({ length: locs.length })
let next = 0
await Promise.all(Array.from({ length: CONCURRENCY }, async () => {
  while (next < locs.length) {
    const index = next++
    const path = new URL(locs[index]).pathname
    try {
      const { status, text } = await get(`${base}${path}`)
      const found = status === 200 ? inspect(text, new URL(locs[index])) : { title: '', canonical: '', hreflang: 0, jsonLd: 0, image: '', words: 0, problems: [`answered ${status}`] }
      results[index] = { path, status, ...found }
    }
    catch (error) {
      results[index] = { path, status: 0, title: '', canonical: '', hreflang: 0, jsonLd: 0, image: '', words: 0, problems: [`not fetched: ${error.message}`] }
    }
  }
}))

for (const result of results) {
  process.stdout.write(`${result.status}\t${result.words}\t${result.hreflang}\t${result.jsonLd}\t${result.image ? 'yes' : 'no'}\t${result.path}\t${result.title}\t${result.canonical}\n`)
  for (const problem of result.problems)
    failures.push(`${result.path}: ${problem}`)
  if (result.status === 200 && result.words < WORD_THRESHOLD)
    warnings.push(`${result.path}: ${result.words} visible words (the threshold of GH-4668 is ${WORD_THRESHOLD})`)
}

// The pages that are out of the index are no part of the sitemap, and each names itself (GH-4777): its title is not the home page's, in the language of its URL
for (const [path, homePath] of [['/settings', '/'], ['/de/settings', '/de'], ['/widget', '/']]) {
  try {
    const [page, home] = await Promise.all([get(`${base}${path}`), get(`${base}${homePath}`)])
    const titleOf = html => decode(/<title>([\s\S]*?)<\/title>/i.exec(html)?.[1] ?? '').trim()
    if (page.status !== 200)
      failures.push(`${path}: answered ${page.status}`)
    else if (titleOf(page.text) === '' || titleOf(page.text) === titleOf(home.text))
      failures.push(`${path}: its title is the home page's ("${titleOf(page.text)}"), not its own`)
  }
  catch (error) {
    failures.push(`${path}: not fetched: ${error.message}`)
  }
}

const total = results.length
process.stdout.write(`\n${total} pages fetched, ${results.filter(result => result.status === 200).length} answered 200, `
  + `${results.filter(result => result.canonical).length} with a canonical link, ${results.filter(result => result.jsonLd > 0).length} with structured data, `
  + `${results.filter(result => result.image).length} with og:image, ${warnings.length} under ${WORD_THRESHOLD} words (warning only)\n`)
if (failures.length > 0) {
  process.stdout.write(`\nFAILED: ${failures.length} problem(s)\n${failures.map(failure => `  ${failure}`).join('\n')}\n`)
  process.exit(1)
}
process.stdout.write('OK\n')
