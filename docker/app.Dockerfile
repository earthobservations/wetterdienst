# ─── base: node + pnpm ────────────────────────────────────────────────────────
FROM node:26-alpine@sha256:6bd9ab43c0ec0190ca7b2d193906cb8b7edf6e7f4afa43ddeccd6452710bffb5 AS base
WORKDIR /app

# Node has not shipped corepack since Node 25, so a pinned one is installed (not the latest, fetched on
# every build; Dependabot does not bump this version: raise it by hand). It provides `pnpm` at the version
# and hash of `packageManager` in app/package.json, which is where that pin lives. Its install scripts
# are not run.
RUN npm install --global --ignore-scripts corepack@0.36.0 && \
    corepack enable pnpm

# ─── deps: install node_modules ───────────────────────────────────────────────
FROM base AS deps

# .pnpmfile.cjs changes what the lockfile resolves (GH-3094), so the install needs it too
COPY app/package.json app/pnpm-lock.yaml app/pnpm-workspace.yaml app/.pnpmfile.cjs ./
# `postinstall` runs this: it writes the API types where the repository's OpenAPI snapshot is, which this image has not
# copied, and then does nothing (GH-3908)
COPY app/scripts ./scripts

RUN pnpm install --frozen-lockfile

# ─── dev: development server ──────────────────────────────────────────────────
FROM deps AS dev

RUN apk add --no-cache curl

COPY app ./

# The dev server listens on localhost unless told otherwise, which a published port cannot reach in a
# container. compose.yml publishes it on 127.0.0.1 of the host (GH-3096).
ENV HOST=0.0.0.0

EXPOSE 4000

CMD ["pnpm", "run", "dev"]

# ─── build: production build ──────────────────────────────────────────────────
FROM deps AS build

COPY app/app ./app
COPY app/i18n ./i18n
COPY app/public ./public
COPY app/server ./server
# the module that publishes Swagger UI's two files under /_swagger-ui/ (GH-3094)
COPY app/modules ./modules
# `shared/` holds types the components import, and since GH-3497 values as well (`shared/utils/seo.ts`, which
# the config, the pages and the server routes import): the build fails without it.
COPY app/shared ./shared
COPY app/nuxt.config.ts ./
# the files the icon scan of the build reads, which the config imports (GH-3527)
COPY app/icon-scan.ts ./
# the documentation (GH-3419): the collection of Nuxt Content, and the pages `modules/docs` converts, which it reads from `../docs` of
# the app (`/docs` here), with the three files of the repository's root that pages include (README, LICENSE, CHANGELOG). What
# `uv run poe docs:generate` writes (the API reference, the parameter glossary) is not here: the image has no Python, and the pages
# that need it say so. Where it comes from is an open decision of that issue.
COPY app/content.config.ts ./
COPY docs /docs
COPY README.md LICENSE.md CHANGELOG.md /

RUN pnpm run build

# ─── prod: production runtime ─────────────────────────────────────────────────
FROM node:26-alpine@sha256:6bd9ab43c0ec0190ca7b2d193906cb8b7edf6e7f4afa43ddeccd6452710bffb5 AS prod
WORKDIR /app

RUN apk add --no-cache curl

COPY --from=build /app/.output/ ./

ENV HOST=0.0.0.0
ENV PORT=4000

# Run unprivileged, as the backend image does (GH-2770): the server parses what a client sends and proxies it to
# the backend. It writes nothing (the rate limiter keeps its store in memory) and listens above 1024, so it needs
# no more than to read the files above, which `COPY` made world-readable (GH-3091). `node` is in the base image.
USER node

EXPOSE 4000

# The page at `/`: the app's own answer, served from its files, which asks no backend (the app is not
# reported unhealthy while the backend restarts) and is outside the rate limit (`isLimited` counts only
# `/api` and `/mcp`), so a probe every 30 s never counts against a client (GH-3346). The server starts
# in about a second. It asks the port the server listens on (`PORT`). A platform that defines a health check
# of its own replaces this one; where it defines none (Coolify's default), a proxy such as Traefik routes by
# this one, as it sends traffic to containers that are healthy or have no health state.
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --start-interval=1s --retries=3 \
    CMD ["sh", "-c", "curl --fail --silent --output /dev/null http://127.0.0.1:$PORT/"]

CMD ["node", "/app/server/index.mjs"]
