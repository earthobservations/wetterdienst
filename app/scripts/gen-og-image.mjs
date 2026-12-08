// Draws `public/og-image.png`, the image of a link preview (GH-4667): 1200 x 630 px, the 1.91:1 that Facebook, LinkedIn, Slack, Mastodon and the
// large card of X show whole, from the app's own icon (`public/icon.svg`), and its name, in the icon's colours and in the face the app
// is set in (Atkinson Hyperlegible Next, from `node_modules`). Run it after a change to the icon or the text:
//
//   pnpm gen:og-image
//
// It uses the Chromium of Playwright, which the end-to-end tests install already (`pnpm exec playwright install chromium`), so no dependency is
// added for it. The picture has no language and no address on purpose (a name, the logo, the providers' acronyms): one file serves every locale, and an instance of its
// own (`NUXT_PUBLIC_SITE_URL`) does not advertise the hosted instance's address in its link previews. Its alternative text is `seo.imageAlt`.
// `tests/unit/head-icons.test.ts` holds the file's size to `OG_IMAGE` of `shared/utils/seo.ts`.
import { Buffer } from 'node:buffer'
import { readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import process from 'node:process'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'

const APP = join(dirname(fileURLToPath(import.meta.url)), '..')
const WIDTH = 1200
const HEIGHT = 630
const OUT = join(APP, 'public', 'og-image.png')

const font = readFileSync(join(APP, 'node_modules/@fontsource-variable/atkinson-hyperlegible-next/files/atkinson-hyperlegible-next-latin-wght-normal.woff2'))
const icon = readFileSync(join(APP, 'public', 'icon.svg'))
const dataUrl = (type, bytes) => `data:${type};base64,${Buffer.from(bytes).toString('base64')}`

// the navy of the icon's tile and of the dark theme's bar (`nuxt.config.ts`): the page, light from the top left to the dark of the bottom right
const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
@font-face { font-family: "Atkinson"; font-weight: 200 800; src: url(${dataUrl('font/woff2', font)}) format("woff2"); }
* { box-sizing: border-box; margin: 0; }
html, body { width: ${WIDTH}px; height: ${HEIGHT}px; overflow: hidden; }
body {
  font-family: "Atkinson", sans-serif;
  color: #ffffff;
  background: linear-gradient(135deg, #17335f 0%, #0b1a33 100%);
  display: flex;
  align-items: center;
  padding: 0 88px;
  gap: 64px;
}
img { width: 344px; height: 344px; flex: none; filter: drop-shadow(0 18px 36px rgba(0, 0, 0, 0.35)); }
.text { display: flex; flex-direction: column; gap: 22px; min-width: 0; }
h1 { font-size: 96px; font-weight: 800; line-height: 1; letter-spacing: -0.02em; white-space: nowrap; }
.bar { width: 96px; height: 10px; border-radius: 5px; background: #ffc93c; }
.providers { font-size: 30px; font-weight: 500; line-height: 1.4; color: #c9d6ee; white-space: nowrap; }
</style>
</head>
<body>
<img src="${dataUrl('image/svg+xml', icon)}" alt="">
<div class="text">
  <h1>Wetterdienst</h1>
  <div class="bar"></div>
  <p class="providers">DWD · NOAA · ECCC · Météo-France<br>MeteoSwiss · SMHI · KNMI · Met&nbsp;Office …</p>
</div>
</body>
</html>`

const browser = await chromium.launch()
try {
  const page = await browser.newPage({ viewport: { width: WIDTH, height: HEIGHT }, deviceScaleFactor: 1 })
  await page.setContent(html)
  await page.evaluate(() => document.fonts.ready)
  writeFileSync(OUT, await page.screenshot({ type: 'png', clip: { x: 0, y: 0, width: WIDTH, height: HEIGHT } }))
}
finally {
  await browser.close()
}
process.stdout.write(`wrote ${OUT} (${WIDTH} x ${HEIGHT})\n`)
