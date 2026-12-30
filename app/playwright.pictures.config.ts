import process from 'node:process'
import { defineConfig, devices } from '@playwright/test'
import base from './playwright.config'

// `pnpm docs:pictures` makes the pictures of the documentation's tool pages (GH-5032) anew, into `public/shots/`: the app
// is built and served as for the end-to-end tests, and every request for data is answered from a recording
// (`tests/pictures/`), so the pictures change with the app and not with the weather.
export default defineConfig({
  ...base,
  testDir: './tests/pictures',
  testMatch: /\.pictures\.ts$/,
  testIgnore: [],
  // no backend is asked: the answers are recorded
  globalSetup: undefined,
  // only the server started here: a `BASE_URL` left in the shell would send the pictures to another host
  use: { ...base.use, baseURL: `http://localhost:${process.env.E2E_PORT || '4000'}` },
  retries: 0,
  workers: 1,
  // a failure in a run with the real map ends it: a new worker would ask for the tiles again
  maxFailures: process.env.PICTURES_REAL_MAP === '1' ? 1 : 0,
  reporter: 'list',
  // no backend: the server's own requests for data go nowhere, so that one running on this machine changes no picture
  webServer: (Array.isArray(base.webServer) ? base.webServer : []).map(server => ({ ...server, env: { ...server.env, NUXT_API_BASE: 'http://127.0.0.1:9' } })),
  projects: [{ name: 'pictures', use: { ...devices['Desktop Chrome'], channel: process.env.PICTURES_CHANNEL || 'chrome' } }],
})
