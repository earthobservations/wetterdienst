import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import * as process from 'node:process'

import tailwindcss from '@tailwindcss/vite'
import { YR_SYMBOLS_ASSET, YR_SYMBOLS_DIR } from './app/utils/weather-symbols'
import { ICON_SCAN } from './icon-scan'
import rehypeDocs from './modules/docs/rehype.mjs'
import { RATE_LIMIT_DEFAULTS } from './server/utils/rateLimit'
import { DOCS_CODE_DAY, DOCS_CODE_NIGHT } from './shared/utils/docs-code-theme'
import { DEFAULT_LOCALE, LOCALES } from './shared/utils/locales'
import { DEFAULT_SITE_URL } from './shared/utils/seo'

// https://nuxt.com/docs/api/configuration/nuxt-config
export default defineNuxtConfig({
  compatibilityDate: '2025-07-15',
  ssr: true,

  // The server parses the tools' intros with MDC (`ToolAbout.vue`, GH-4668), whose front-matter reader is `yaml`. @nuxtjs/mdc has Nuxt transpile it, which
  // puts it into the bundle of the server, and the build of `yaml` that Node resolves (CommonJS, `require("process")`) fails in the ES module the server is.
  // The build for browsers is plain ESM and needs nothing of Node, which is all a front matter, that the intros do not have, asks of it. `yaml` is a
  // dependency of the app so that this path is there under pnpm.
  alias: { yaml: join(dirname(createRequire(import.meta.url).resolve('yaml/package.json')), 'browser', 'index.js') },

  typescript: {
    typeCheck: false,
    strict: true,
  },

  app: {
    head: {
      // `viewport-fit=cover`: the page is laid out to the window's edges and `env(safe-area-inset-*)` reports what a notch, the
      // status bar or the home indicator takes (main.css, `--safe-*`). Without it iOS Safari lays the page out inside them and
      // draws it under its translucent bottom bar, which showed as a strip of the page under the tab bar (GH-3761).
      viewport: 'width=device-width, initial-scale=1, viewport-fit=cover',
      // no `title`: the page's own (`app/app.vue`, the sentence that says what the site is, in the visitor's language) and
      // the server's (`server/plugins/seo-head.ts`) are the document's, and a default here would be the title of a page
      // that names none, with the app's name after it
      // the icon of the tab and the home screen (GH-3431): the SVG for current browsers, the ICO (16, 32 and 48 px)
      // for the ones that ask for `/favicon.ico`, the PNGs of 48, 96 and 192 px for the crawlers that skip an SVG or an
      // icon that is too small (GH-4619), the PNG for iOS. All are files of `public/`, drawn from `icon.svg`.
      link: [
        { rel: 'icon', type: 'image/svg+xml', href: '/icon.svg' },
        { rel: 'icon', href: '/favicon.ico', sizes: '16x16 32x32 48x48' },
        { rel: 'icon', type: 'image/png', href: '/icon-48.png', sizes: '48x48' },
        { rel: 'icon', type: 'image/png', href: '/icon-96.png', sizes: '96x96' },
        { rel: 'icon', type: 'image/png', href: '/icon-192.png', sizes: '192x192' },
        { rel: 'apple-touch-icon', href: '/apple-touch-icon.png' },
        // the body face, asked for by the shell while the app's script loads, so the text the script lays out is
        // laid out in it once (`modules/fonts.ts`, main.css). `crossorigin`: a font is fetched in CORS mode, and a
        // preload in another mode would be fetched twice.
        { rel: 'preload', as: 'font', type: 'font/woff2', href: '/_typefaces/atkinson-hyperlegible-next-latin-wght-normal.woff2', crossorigin: '' },
      ],
      // the colour of the browser's own bar on a phone: the header's, white by day and the logo's navy by night
      meta: [
        { name: 'theme-color', content: '#ffffff', media: '(prefers-color-scheme: light)' },
        { name: 'theme-color', content: '#0b1a33', media: '(prefers-color-scheme: dark)' },
      ],
    },
  },

  // The icons of Nuxt UI's own components (a select's chevron, a dialog's close button, the spinner of a button
  // that loads), in the app's one set, Phosphor (GH-3518). Here rather than in app/app.config.ts because the
  // build reads them from here for the client bundle of @nuxt/icon (Nuxt UI's `icon:clientBundleIcons` hook);
  // the app config of the build and of the page is the same object.
  appConfig: {
    ui: {
      icons: {
        arrowDown: 'i-ph-arrow-down',
        arrowLeft: 'i-ph-arrow-left',
        arrowRight: 'i-ph-arrow-right',
        arrowUp: 'i-ph-arrow-up',
        caution: 'i-ph-warning-circle',
        check: 'i-ph-check',
        chevronDoubleLeft: 'i-ph-caret-double-left',
        chevronDoubleRight: 'i-ph-caret-double-right',
        chevronDown: 'i-ph-caret-down',
        chevronLeft: 'i-ph-caret-left',
        chevronRight: 'i-ph-caret-right',
        chevronUp: 'i-ph-caret-up',
        close: 'i-ph-x',
        copy: 'i-ph-copy',
        copyCheck: 'i-ph-check',
        dark: 'i-ph-moon',
        drag: 'i-ph-dots-six-vertical',
        ellipsis: 'i-ph-dots-three',
        error: 'i-ph-x-circle',
        external: 'i-ph-arrow-up-right',
        eye: 'i-ph-eye',
        eyeOff: 'i-ph-eye-slash',
        file: 'i-ph-file',
        folder: 'i-ph-folder',
        folderOpen: 'i-ph-folder-open',
        hash: 'i-ph-hash',
        info: 'i-ph-info',
        light: 'i-ph-sun',
        loading: 'i-ph-circle-notch',
        menu: 'i-ph-list',
        minus: 'i-ph-minus',
        panelClose: 'i-ph-sidebar-simple',
        panelOpen: 'i-ph-sidebar-simple',
        plus: 'i-ph-plus',
        reload: 'i-ph-arrow-counter-clockwise',
        search: 'i-ph-magnifying-glass',
        stop: 'i-ph-square',
        star: 'i-ph-star',
        success: 'i-ph-check-circle',
        system: 'i-ph-monitor',
        tip: 'i-ph-lightbulb',
        upload: 'i-ph-upload-simple',
        warning: 'i-ph-warning',
      },
    },
  },

  css: [
    '~/assets/css/main.css',
    'leaflet/dist/leaflet.css',
  ],

  modules: [
    '@nuxt/eslint',
    '@nuxt/icon',
    '@nuxt/content',
    '@nuxt/ui',
    '@nuxtjs/i18n',
    '@nuxtjs/leaflet',
    '@vueuse/nuxt',
    'nuxt-security',
    '@nuxt/test-utils/module',
  ],

  i18n: {
    locales: LOCALES.map(locale => ({ ...locale })),
    defaultLocale: DEFAULT_LOCALE,
    // A URL for each language (GH-4669): English has none, so `/about` is English and every link ever given out shows it; the other languages
    // are prefixed, `/de/about`. The documentation and the widget have no prefix (`defineI18nRoute(false)` on their pages).
    strategy: 'prefix_except_default',
    vueI18n: 'i18n.config.ts',
    // No detection, so no redirect, on the server or in the browser: the language of a URL is the language it names, whoever asks, a crawler
    // included (GH-4669). What the visitor picked is remembered by the app itself (`app/plugins/remembered-language.client.ts`, the `wd_lang_pick` cookie),
    // and only it moves them: a script of the head, before the app starts (`shared/utils/language-move.ts`). The module's cookie would be written for any language a page is opened in, a shared link's too.
    detectBrowserLanguage: false,
  },

  devtools: { enabled: true },

  // The icons come from this app's own server (GH-3111): the two sets are installed (`@iconify-json/*`) and
  // the server bundle serves them. Phosphor is the app's one set (GH-3518); Simple Icons is for the marks of the
  // brands Phosphor has none of (JetBrains, Anthropic, Python). The icons the app names in its own files are
  // bundled with the page as well (`clientBundle.scan`), so a page draws them with its first paint, without a
  // request each. `provider` is set because @nuxt/icon picks `iconify`, which asks
  // api.iconify.design for every icon, whenever `ssr` is false (it was, until GH-4668); it is kept as it is. `localApiEndpoint` is outside
  // `/api`, which the app proxies to the backend. `fallbackToApi: false` keeps a name that no set has from
  // being asked of the third party: it is an icon missing, not a request.
  icon: {
    provider: 'server',
    serverBundle: {
      collections: ['ph', 'simple-icons'],
    },
    clientBundle: {
      scan: ICON_SCAN,
    },
    localApiEndpoint: '/_nuxt_icon',
    fallbackToApi: false,
  },

  // No `host`: `nuxt dev` listens on localhost, where Nuxt DevTools is reachable by this machine only (GH-3096).
  // The dev container sets `HOST=0.0.0.0` (compose.yml, docker/app.Dockerfile), because a published port
  // reaches nothing that listens on the loopback of the container.
  devServer: {
    port: 4000,
  },

  runtimeConfig: {
    // The rate limit of the server (`server/middleware/rate-limit.ts`, GH-3093). Every key is set at run time,
    // by `NUXT_RATE_LIMIT_<KEY>` (see docs/web-app/run-your-own.md): the limit and its window, which count the requests
    // that cost something (not the pages or the catalogue routes), and the header to read a client's address
    // from, which is none: the address of the connection, the only one a client cannot choose.
    rateLimit: {
      // the e2e suite is one client, and a run went over the limit: the last tests were answered 429, which
      // ones depending on how fast the runner was. The suite's own build and server switch the limit off
      // (`WD_E2E`, set by playwright.config.ts); no other build does.
      enabled: process.env.WD_E2E !== '1',
      tokens: RATE_LIMIT_DEFAULTS.tokens,
      windowSeconds: RATE_LIMIT_DEFAULTS.windowSeconds,
      // the images of the radar's frames have a bucket of their own (`NUXT_RATE_LIMIT_FRAME_TOKENS`, GH-3788)
      frameTokens: RATE_LIMIT_DEFAULTS.frameTokens,
      // the requests of one client that wait for the backend at once (`NUXT_RATE_LIMIT_IN_FLIGHT`, GH-4901)
      inFlight: RATE_LIMIT_DEFAULTS.inFlight,
      clientIpHeader: '',
    },
    // The origins whose pages may read the app's answers, a list separated by commas (`NUXT_CORS_ALLOWED_ORIGINS`):
    // none, so only the app's own page does (GH-3095). `server/middleware/cors.ts`.
    corsAllowedOrigins: '',
    // The backend's `/api` URL, which the app's proxies call (`server/utils/apiBase.ts`). Private, so no page
    // carries it, and set at run time by `NUXT_API_BASE` (GH-3096). Empty means: the old `NUXT_PUBLIC_API_BASE`
    // if that is set (deprecated), else `http://localhost:7890/api`.
    apiBase: '',
    // The name Google Search Console gives for the verification file of an HTML-file property, `google54ae9a07758f51bd`
    // (a trailing `.html` is accepted): the server then answers `/<name>.html` with the line Google expects
    // (`server/middleware/google-site-verification.ts`, GH-4108). Private and set at run time by
    // `NUXT_GOOGLE_SITE_VERIFICATION`; empty, nothing is answered, and a value that is no name is ignored with a warning.
    // Not a file of `public/`, which every build and every self-hosted instance would serve as its own.
    googleSiteVerification: '',
    // The search of places by name (GH-3790, GH-3791): this server asks Photon (photon.komoot.io) for them, for the search of the header
    // (`server/utils/placesSearch.ts`). `NUXT_PLACES_SEARCH=off` is the operator's switch: the route then asks nobody and the search shows
    // no places (`on`, `true`, `1`, `yes` and `enabled` leave it on; any other text switches it off, so that a typing mistake never leaves
    // it running). `NUXT_PLACES_PHOTON_BASE` is the address of Photon's API, empty for komoot's public server: a self-hosted Photon, or the
    // stand-in the end-to-end tests ask (`tests/e2e/mock-photon.mjs`, which `playwright.config.ts` sets it to).
    placesSearch: 'on',
    placesPhotonBase: '',
    // `NUXT_PLACES_E2E=1`, set by the end-to-end suite for its own server only: `GET /_search/places?probe=1` then says where the server would send its
    // requests, which the suite checks to be its stand-in before it runs, so that no test can reach komoot's server (`tests/e2e/global-setup.ts`).
    placesE2e: '',
    // The day of the app release the build is of, `YYYY-MM-DD`, for the `<lastmod>` of the app's own pages in the sitemap (GH-4667). Set by the
    // build (`modules/app-release.ts`, from `CHANGELOG_APP.md`) where it can be backed; `NUXT_APP_LASTMOD` sets it at run time; empty: no `lastmod`.
    appLastmod: '',
    public: {
      // The address the app is reached at, for what names the pages to the outside: the canonical link and `og:url` of
      // each page, the sitemap and `robots.txt` (`shared/utils/seo.ts`, GH-3497). Public, because the page writes the
      // canonical link itself. The hosted instance's; an instance of its own sets `NUXT_PUBLIC_SITE_URL` (docs/web-app/run-your-own.md).
      siteUrl: DEFAULT_SITE_URL,
    },
  },

  vite: {
    // The end-to-end suite's build tells where the browser's first render differs from the server's (`tests/e2e/ssr-hydration.spec.ts`, GH-4668): Vue says
    // so on the console in development, and in a production build only with this on. No other build has it.
    define: process.env.WD_E2E === '1' ? { __VUE_PROD_HYDRATION_MISMATCH_DETAILS__: 'true' } : {},
    plugins: [
      tailwindcss() as any,
    ],
    optimizeDeps: {
      include: ['leaflet', 'leaflet.markercluster'],
    },
    build: {
      rollupOptions: {
        onwarn(warning, warn) {
          // @tailwindcss/vite doesn't emit sourcemaps for its CSS transform yet
          // (upstream limitation: https://github.com/tailwindlabs/tailwindcss/issues/17926),
          // which floods the build log with a benign warning on every chunk.
          if (warning.code === 'SOURCEMAP_BROKEN' && warning.plugin === '@tailwindcss/vite:generate:build') {
            return
          }
          warn(warning)
        },
      },
    },
  },

  // Module configurations
  colorMode: {
    classSuffix: '',
    classPrefix: '',
    preference: 'system',
    fallback: 'light',
  },

  // The documentation (GH-3419): `modules/docs` converts `../docs` into `.docs-build/content`, which the
  // collection of `content.config.ts` reads. `nativeSqlite`: Node's own `node:sqlite` is the database, so no native
  // module (better-sqlite3, whose install script pnpm-workspace.yaml does not allow) is needed.
  content: {
    experimental: { nativeSqlite: true },
    build: {
      markdown: {
        toc: { depth: 3, searchDepth: 3 },
        // the space of a line break between two words, and the paragraphs of a callout (GH-5100, GH-5109)
        rehypePlugins: { '~~/modules/docs/rehype.mjs': { instance: rehypeDocs } },
        highlight: {
          // all three keys Nuxt UI sets (it gives Material's pale themes to any that is left out, GH-5029)
          theme: { default: DOCS_CODE_DAY, light: DOCS_CODE_DAY, dark: DOCS_CODE_NIGHT },
          langs: ['python', 'bash', 'json', 'html', 'ini', 'yaml', 'xml', 'markdown', 'sql', 'javascript'],
        },
      },
    },
  },

  eslint: {
    config: {
      standalone: false,
    },
  },

  leaflet: {
    markerCluster: true,
  },

  security: {
    // Both are the app's own middleware, because nuxt-security's are fixed when the app is built, count every
    // route in one bucket, trust the leftmost `X-Forwarded-For` and answer `access-control-allow-origin: *`
    // (`server/middleware/rate-limit.ts` and `cors.ts`, GH-3093 and GH-3095).
    rateLimiter: false,
    corsHandler: false,
    // nuxt-security's default (`true`) sets `vite.esbuild.drop = ['console', 'debugger']`, which Vite 8 (Oxc) ignores
    // with a warning on every build, so it never removed anything (GH-3366). It stays off rather than ported to
    // `rolldownOptions.output.minify.compress.dropConsole`: the app reports a failed chart, map or DuckDB query
    // with `console.error` on purpose (the specs assert it), and that is what a bug report needs from a browser.
    removeLoggers: false,
    // nuxt-security's `xssValidator` is off for the whole app (GH-4364). For a POST it calls h3's `readBody`, which
    // reads the whole body into memory before any route runs, on any path, one that does not exist included, and
    // its `requestSizeLimiter` looks only at a declared `Content-Length` of a POST, PUT or DELETE: a chunked body
    // of 16 MiB was read whole. Nothing needs it. The app's server takes a body in one route only, `/mcp`
    // (JSON-RPC, which the backend validates; its proxy caps what it reads, `server/utils/mcpProxy.ts`); the
    // `/api` proxy and every other route are GET and read none. It is no defence against injection either: the
    // page escapes what it shows (Vue), and the Content-Security-Policy below is what limits a script on a page. For a GET it
    // only filtered the query, which no route of the app puts in a page unescaped.
    xssValidator: false,
    headers: {
      // nuxt-security defaults this to 'no-referrer', which strips the Referer
      // header. OpenStreetMap's tile servers reject refererless requests
      // ("Access denied, referer required"), so send the origin cross-origin.
      referrerPolicy: 'strict-origin-when-cross-origin',
      // nuxt-security's default switches the browser's Geolocation API off for the page (`geolocation=()`), which
      // would make "Use my location" (GH-3651) fail as a refusal that no setting of the browser can undo. The page
      // itself may ask (on the reader's press, and the browser asks the reader); no frame of another origin may.
      // The module's default for fullscreen is `fullscreen=()`, which switches the Fullscreen API off for the page: the full-screen
      // button of the map (GH-4227) would then always be the app's own covering of the page, which is the fall-back of a browser
      // that has no API for an element. The page itself may ask (on the reader's press); no frame of another origin may.
      // Camera, microphone and screen capture stay as the module has them.
      permissionsPolicy: { geolocation: ['self'], fullscreen: ['self'] },
      contentSecurityPolicy: {
        // No script, worker or request goes to a CDN (GH-3094): DuckDB-wasm (`QueryPanel.vue`) and Swagger UI
        // (`/docs`) are the app's own files, and the browser calls only this origin; the backend is reached by
        // the server's proxies, and the icons come from `/_nuxt_icon` (GH-3111).
        // No `'unsafe-eval'`: nothing evaluates a string (ECharts, Leaflet, Vue and the i18n messages run under
        // this policy; Zod probed it, see `useSettings.ts`). `'wasm-unsafe-eval'` is for DuckDB's module, which
        // the worker compiles: Chrome gives a worker the policy of its script, which has none, but a browser
        // that gives it the page's needs it, and it allows WebAssembly, no string.
        // Scripts: nuxt-security gives every response its own nonce, puts it on the page's `<script>` elements
        // and into the header where `'nonce-{{nonce}}'` stands. Without that entry the page carried nonces the
        // header did not know, and `'unsafe-inline'` was what let its inline scripts run, injected ones too
        // (GH-3112). `style-src` keeps its `'unsafe-inline'`, which
        // is a question of its own (inline styles cannot run code).
        'default-src': ['\'self\''],
        'connect-src': ['\'self\''],
        'img-src': ['\'self\'', 'data:', 'blob:', 'https://*.tile.openstreetmap.org', 'https://avatars.githubusercontent.com'],
        'script-src': ['\'self\'', '\'nonce-{{nonce}}\'', '\'wasm-unsafe-eval\''],
        'worker-src': ['\'self\''],
        'child-src': ['\'self\''],
        'style-src': ['\'self\'', '\'unsafe-inline\''],
        'font-src': ['\'self\'', 'data:'],
        'base-uri': ['\'none\''],
        'form-action': ['\'self\''],
        'frame-ancestors': ['\'self\''],
        'object-src': ['\'none\''],
      },
    },
  },

  hooks: {
    // The tour (GH-5035) is fetched when its button is pressed, and not ahead of it: the server's page would otherwise ask for it as a prefetch of every reader
    'build:manifest': (manifest) => {
      for (const [source, chunk] of Object.entries(manifest)) {
        // by the file's path, and by the chunk's name for the part the tours share, whose key is a hash
        if ([source, chunk.name, chunk.file].some(of => /(?:^|\/)[A-Z]\w*Tour\b/.test(of ?? '')))
          chunk.prefetch = chunk.preload = false
        // The live example of the documentation (GH-5175) loads its map and chart, and with them Leaflet and ECharts, once it is scrolled to: the
        // server's page would otherwise ask for them as prefetches of every reader
        if (source.endsWith('DocsLiveEstimate.vue'))
          chunk.dynamicImports = []
      }
    },
  },

  routeRules: {
    // The widget is drawn by the browser alone, as the whole app was before GH-4668: its `?theme=` is the widget's own and must leave the reader's saved scheme as it
    // is (GH-3619), which the colour-mode module, taking a page the server drew over, would overwrite with its default; and it is a frame for other sites, no page to find.
    '/widget': { ssr: false },
    // The page is sent with `Cross-Origin-Embedder-Policy: credentialless` (nuxt-security), and a browser then
    // refuses a worker whose script comes without one (`ERR_BLOCKED_BY_RESPONSE`). DuckDB-wasm's worker is a file
    // of the app now (GH-3094), a blob of the page's own before, which took the page's policy. nuxt-security sets
    // it for the page only, so the assets say it themselves.
    '/_nuxt/**': { headers: { 'Cross-Origin-Embedder-Policy': 'credentialless' } },
    // The charts of the recorded outputs of the documentation (GH-4873): files of the site's own origin that another job drew, so
    // that opened by its address one runs and loads nothing
    '/docs-outputs/**': { headers: { 'Content-Security-Policy': 'default-src \'none\'; style-src \'unsafe-inline\'; sandbox' } },
    // The `/mcp` proxy owns the limit of a request body (`MAX_BODY_BYTES`, the backend's 4 MiB) and forwards the
    // body of a POST (JSON-RPC, which the backend validates) as it came. nuxt-security's `requestSizeLimiter`
    // answers 413 from 2,000,000 bytes, below the backend's limit, so it is off here (GH-4362). Its `xssValidator`
    // is off for the whole app, see `security` above (GH-4364).
    // (`/mcp/**` matches `/mcp` as well; the plain key is belt and braces)
    '/mcp': { security: { requestSizeLimiter: false } },
    '/mcp/**': { security: { requestSizeLimiter: false } },
    // Who may frame `/widget` is not a rule of this list: see `server/plugins/widget-frame.ts`.
  },

  nitro: {
    compressPublicAssets: true,
    serveStatic: true,
    // The server draws the forecast as an image (`/meteogram.svg`, GH-4583) with Yr's weather symbols inline, which it reads from the bundle: the folder is
    // a server asset, as `server/utils/yrSymbols.ts` reads it, and not a file the running server would look for beside itself
    serverAssets: [{ baseName: YR_SYMBOLS_ASSET, dir: YR_SYMBOLS_DIR }],
  },
})
