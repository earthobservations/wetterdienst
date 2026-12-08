// The pictures of the tools' About panels (GH-4673): checks `about-images.json` against the files the app serves and, on request, against Wikimedia Commons, and
// downloads the originals again so that a file can be made anew.
//
//   node scripts/about-images.mjs                  the files: each is in `public/about/`, is the size and has the hash the manifest says, and is under 150 KB
//   node scripts/about-images.mjs --online         and the licence, the author (where the API gives one), the credit line and the original's address on Commons are still the manifest's
//   node scripts/about-images.mjs --fetch <dir>    downloads each original into an empty directory (`<tool>.<extension>`), to resize with the manifest's `recipe`
//
// Only commons.wikimedia.org (the API) and upload.wikimedia.org (the files) are asked, with a User-Agent that names the repository and nothing of a person.
// A picture is never fetched by a visitor's browser: the app serves its own copy, so the Content-Security-Policy and the privacy policy are as they were.

import { Buffer } from 'node:buffer'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'

const APP = join(dirname(fileURLToPath(import.meta.url)), '..')
const manifest = JSON.parse(readFileSync(join(APP, 'scripts', 'about-images.json'), 'utf8'))
const MAX_BYTES = 150 * 1024
const problems = []

function strip(html) {
  return String(html ?? '').replace(/<[^>]+>/g, '').replace(/\s+/g, ' ').trim()
}

async function get(url) {
  const response = await fetch(url, { headers: { 'User-Agent': manifest.userAgent } })
  if (!response.ok)
    throw new Error(`${url}: ${response.status}`)
  return response
}

function checkFiles() {
  for (const [tool, image] of Object.entries(manifest.images)) {
    for (const file of image.files) {
      const path = join(APP, 'public', file.src)
      if (!existsSync(path)) {
        problems.push(`${tool}: ${file.src} is not in public/`)
        continue
      }
      const bytes = readFileSync(path)
      if (bytes.length !== file.bytes)
        problems.push(`${tool}: ${file.src} is ${bytes.length} bytes, the manifest says ${file.bytes}`)
      if (bytes.length > MAX_BYTES)
        problems.push(`${tool}: ${file.src} is over 150 KB`)
      const hash = createHash('sha256').update(bytes).digest('hex')
      if (hash !== file.sha256)
        problems.push(`${tool}: ${file.src} has the hash ${hash}, the manifest says ${file.sha256}`)
    }
  }
  const served = new Set(Object.values(manifest.images).flatMap(image => image.files.map(file => file.src.replace('/about/', ''))))
  // the README names each picture's licence and author, so that the folder says it is not under the repository's MIT licence
  const readme = readFileSync(join(APP, 'public', 'about', 'README.md'), 'utf8')
  for (const [tool, image] of Object.entries(manifest.images)) {
    for (const needle of [image.author, image.commons, ...image.files.map(file => file.src.replace('/about/', ''))]) {
      if (!readme.includes(needle))
        problems.push(`${tool}: public/about/README.md does not name ${needle}`)
    }
  }
  for (const name of readdirSync(join(APP, 'public', 'about')).filter(name => name !== 'README.md' && !served.has(name)))
    problems.push(`public/about/${name} is in no entry of the manifest`)
}

async function checkOnline() {
  for (const [tool, image] of Object.entries(manifest.images)) {
    const title = decodeURIComponent(image.commons.split('/wiki/')[1])
    const query = new URLSearchParams({ action: 'query', prop: 'imageinfo', iiprop: 'url|extmetadata|size|mime', titles: title, format: 'json' })
    const data = await (await get(`https://commons.wikimedia.org/w/api.php?${query}`)).json()
    const info = Object.values(data.query.pages)[0]?.imageinfo?.[0]
    if (!info) {
      problems.push(`${tool}: ${title} is not on Commons any more`)
      continue
    }
    const meta = info.extmetadata
    const said = key => strip(meta[key]?.value)
    if (said('LicenseShortName') !== image.license)
      problems.push(`${tool}: the licence on Commons is "${said('LicenseShortName')}", the manifest says "${image.license}"`)
    // a file whose author the API does not give (public domain by a template naming a user) is the manifest's note
    if (said('Artist') && said('Artist') !== image.author)
      problems.push(`${tool}: the author on Commons is "${said('Artist')}", the manifest says "${image.author}"`)
    // the credit line of the file page ("Own work"); the manifest writes "(none)" for a file that has none
    if ((said('Credit') || '(none)') !== image.credit)
      problems.push(`${tool}: the credit on Commons is "${said('Credit') || '(none)'}", the manifest says "${image.credit}"`)
    if (info.url.split('?')[0] !== image.original)
      problems.push(`${tool}: the original is at ${info.url}, the manifest says ${image.original}`)
  }
}

async function fetchOriginals(dir) {
  mkdirSync(dir, { recursive: true })
  if (readdirSync(dir).length)
    throw new Error(`${dir} is not empty`)
  for (const [tool, image] of Object.entries(manifest.images)) {
    const url = new URL(image.original)
    if (url.hostname !== 'upload.wikimedia.org')
      throw new Error(`${tool}: ${image.original} is not on upload.wikimedia.org`)
    const bytes = Buffer.from(await (await get(image.original)).arrayBuffer())
    writeFileSync(join(dir, `${tool}.${url.pathname.split('.').pop().toLowerCase()}`), bytes)
    console.warn(`${tool}: ${bytes.length} bytes from ${image.original}`)
  }
}

const args = process.argv.slice(2)
if (args[0] === '--fetch') {
  if (!args[1])
    throw new Error('--fetch needs the directory to download into')
  await fetchOriginals(args[1])
}
else {
  checkFiles()
  if (args.includes('--online'))
    await checkOnline()
  if (problems.length) {
    console.error(problems.join('\n'))
    process.exit(1)
  }
  console.warn(`${Object.keys(manifest.images).length} pictures, all as the manifest says`)
}
