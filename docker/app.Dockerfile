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

# ─── docs: the pages the code makes (GH-3419) ─────────────────────────────────
# The parameter glossary, the tables of the extensions and the API reference of the documentation are written by Python
# (`docs/_gen/generate.py`, `uv run poe docs:generate`: the provider metadata is imported, the source read by griffe). This stage
# runs it and hands the Markdown it wrote to the build below; nothing of Python is in the stages after it, so the image that runs
# has none. The `docs` group only, no extras and no dev group: the lock holds no duckdb for it (the `duckdb` and `sql` extras bring
# it), and the generator imports none (the same install, outside Docker, wrote the same 5 pages and 51 objects with `duckdb` and `h5py` not installed). The
# install reaches the package index; the generator reaches nothing.
# Python 3.14, not the 3.15 of docker/Dockerfile: the `docs` group installs from the lock on 3.15 as well (checked, with the same pages
# written), but pyyaml 6.0.3 has no wheel for 3.15 on Linux and the slim image has no compiler, so it would be built from source here;
# 3.14 is what docs.yml generates the pages with.
FROM python:3.14-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS docs

# the uv of .tool-versions, kept by hand: bump both with the digest of that release (Dependabot bumps only this), as docker/Dockerfile does
COPY --from=ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff /uv /bin/

ENV UV_NO_DEV=1
ENV UV_LINK_MODE=copy
ENV UV_PYTHON_DOWNLOADS=never

WORKDIR /w

# the dependencies first, from the two files that name them: a change to a page or to the source leaves this layer cached
COPY uv.lock pyproject.toml ./
RUN --mount=type=cache,id=uv,target=/root/.cache/uv \
    uv sync --frozen --group docs --no-install-project

# what the generator reads: the source of the package (static for griffe, imported for the metadata), the pages that ask for
# objects of it, and the files the project's metadata names
COPY src ./src
COPY README.md LICENSE.md NOTICE.md CHANGELOG.md ./
COPY docs ./docs
RUN --mount=type=cache,id=uv,target=/root/.cache/uv \
    uv sync --frozen --group docs

# A build that wrote no page, or an empty one, fails here, and not as a page that says it is "generated at build time and not there": the
# generator exits non-zero for an empty page or no object, and each file below is one the pages include.
RUN uv run --frozen --group docs python docs/_gen/generate.py --out /w/.docs-generated && \
    cd /w/.docs-generated && \
    for f in parameter-glossary.md aggregation-definitions.md timestamp-position-definitions.md mosmix-elements.md provider-licenses.md warning-codes.md \
             manifest.json api/wetterdienst.core.interpolate.md; do \
      test -s "$f" || { echo "the docs stage wrote no $f" >&2; exit 1; }; \
    done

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
# the app (`/docs` here), with the three files of the repository's root that pages include (README, LICENSE, CHANGELOG), and what the
# stage `docs` above generated, from `../.docs-generated`. WD_DOCS_STRICT: a link, an anchor or a generated page that is not there
# fails the build of the image (the same check as `docs.yml`) and is not shipped as a page that says so. The pages of the tools include the
# intros of `app/i18n/about/` (GH-4672) as `../app/i18n/about/` from `/docs`, which is `/app/i18n/about` because `WORKDIR` is `/app` and
# `COPY app/i18n ./i18n` above puts them there: a different `WORKDIR` or a path for the folder of the docs breaks those includes (a problem, so the build fails).
COPY app/content.config.ts ./
COPY docs /docs
# What the documentation's sitemap dates are made of (GH-4667): the image has no `.git` (`.dockerignore`), so
#   CHANGELOG_APP.md   gives the day of the app release the build is of, for the `<lastmod>` of the app's own pages (`modules/app-release.ts`)
#   changelog.d/       entry files the release has not taken up: with one for the app, its pages get no `<lastmod>` (GH-5243). Its README keeps the
#                      folder there after a release has emptied it.
#   .docs-dates.json   is the day each file of the documentation was last committed, which `docker-publish-app.yml` writes on a checkout of the
#                      whole history (`app/scripts/docs-dates.mjs`) and `modules/docs/build.ts` reads where there is no git. A build that has none
#                      (a local `docker build`) is not an error: the bracket makes the pattern one that may match nothing, and the pages have no `lastmod`.
#   .docs-outputs.json is what the `{code-cell}` blocks of the documentation printed, which the release records (the job `docs_outputs` of
#                      `docker-publish-app.yml`, GH-5178) and `modules/docs/outputs.ts` reads as data. A build that has none shows the code alone.
COPY README.md LICENSE.md CHANGELOG.md CHANGELOG_APP.md .docs-dates.jso[n] .docs-outputs.jso[n] /
COPY changelog.d /changelog.d
COPY --from=docs /w/.docs-generated /.docs-generated
ENV WD_DOCS_STRICT=1
ENV WD_DOCS_OUTPUTS=/.docs-outputs.json

RUN pnpm run build

# ─── prod: production runtime ─────────────────────────────────────────────────
FROM node:26-alpine@sha256:6bd9ab43c0ec0190ca7b2d193906cb8b7edf6e7f4afa43ddeccd6452710bffb5 AS prod
WORKDIR /app

RUN apk add --no-cache curl

COPY --from=build /app/.output/ ./

ENV HOST=0.0.0.0
ENV PORT=4000
# The documentation is drawn by the server (GH-4668), which asks Nuxt Content's SQLite database, a file it makes at its first query. By default
# it is made beside the server, which this unprivileged user cannot write; /tmp it can.
ENV NUXT_CONTENT_DATABASE_FILENAME=/tmp/contents.sqlite

# Run unprivileged, as the backend image does (GH-2770): the server parses what a client sends and proxies it to
# the backend. It writes only the documentation's database (below; the rate limiter keeps its store in memory) and listens above 1024, so it needs
# no more than to read the files above, which `COPY` made world-readable (GH-3091). `node` is in the base image.
USER node

EXPOSE 4000

# The `robots.txt`: the app's own answer, written by the server from its own configuration, which asks no backend (the app is not
# reported unhealthy while the backend restarts or hangs: the page at `/` is drawn by the server since GH-4668 and waits for the backend's
# catalogue for up to 8 s) and is outside the rate limit (`isLimited` counts only `/api` and `/mcp`), so a probe every 30 s never counts
# against a client (GH-3346). The server starts in about a second. It asks the port the server listens on (`PORT`). A platform that
# defines a health check of its own replaces this one; where it defines none (the default of some hosting platforms), a proxy such as
# Traefik routes by this one, as it sends traffic to containers that are healthy or have no health state.
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --start-interval=1s --retries=3 \
    CMD ["sh", "-c", "curl --fail --silent --output /dev/null http://127.0.0.1:$PORT/robots.txt"]

CMD ["node", "/app/server/index.mjs"]
