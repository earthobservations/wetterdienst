#!/bin/bash
# Starts an app image and asks it for the pages a release has to serve: the page drawn by the server, the generated
# pages of the documentation, and the HEALTHCHECK of the image. One script for what `build_and_test_app` runs on
# the image it has built and what the `docker_app_check` job of `docker-publish-app.yml` runs on the digest that
# was pushed, on each platform's own runner (GH-4951).
#
#   check-image-app.sh <image> [<architecture>]
#
# <image> is anything `docker run` takes: a local tag, or `ghcr.io/...@sha256:...`. With an <architecture>
# (`amd64`, `arm64`) the script fails unless the image it has pulled is that one. `PORT` (default 4000) is the
# port on the host.

set -euo pipefail

image=${1:?usage: check-image-app.sh <image> [<architecture>]}
expected_arch=${2:-}
port=${PORT:-4000}
base="http://127.0.0.1:${port}"

if [ -n "${expected_arch}" ]; then
  # a local tag has nothing to pull
  docker image inspect "${image}" > /dev/null 2>&1 || docker pull --quiet "${image}" > /dev/null
  arch=$(docker image inspect --format '{{.Architecture}}' "${image}")
  if [ "${arch}" != "${expected_arch}" ]; then
    echo "::error::${image} is an ${arch} image, not ${expected_arch}"
    exit 1
  fi
fi

name="wd-app-$$"
work=$(mktemp -d)
# cleanup must not turn a passing run red, nor mask why a failing one failed
trap 'docker rm -f "${name}" > /dev/null 2>&1 || true; rm -rf "${work}"' EXIT

# A build proves the image assembles, not that it boots. A missing runtime file, a bad CMD or
# a server that exits on start all produce an image that builds green and serves nothing, and
# this is the artifact that gets deployed -- so it is started and asked for a page first.
docker run -d --name "${name}" -p "127.0.0.1:${port}:4000" "${image}" > /dev/null

# `--max-time` matters more than it looks: `-p` binds the host port the moment the
# container starts, so a server that accepts connections and then never answers -- one of
# the half-boots this script exists to catch -- would block the first curl indefinitely and
# hang the job rather than fail it. The deadline is wall clock for the same reason.
deadline=$((SECONDS + 90))
while [ "${SECONDS}" -lt "${deadline}" ]; do
  if curl -fsS --max-time 5 -o "${work}/index.html" "${base}/"; then
    served=1
    break
  fi
  sleep 2
done

if [ -z "${served:-}" ]; then
  echo "::error::the image served nothing on :${port} within 90s"
  docker logs "${name}"
  exit 1
fi

# 200 from something is not enough: it has to be our shell, with the client bundle
# mounted into it. The server draws the page (GH-4668) and answers 200 with an error where the backend is not there, so this page is served without it. The title is not
# compared whole: the server writes it per path and language (GH-3497), and a request with
# no Accept-Language or cookie gets the English one (a crawler's), which starts with the app's name.
if ! grep -q '<title>Wetterdienst' "${work}/index.html" \
  || ! grep -q 'id="__nuxt"' "${work}/index.html" \
  || ! grep -q '<script[^>]*src="/_nuxt/' "${work}/index.html" \
  || ! grep -q '<h1' "${work}/index.html"; then
  echo "::error::the page served on :${port} is not the wetterdienst page, drawn by the server"
  head -c 2000 "${work}/index.html"
  docker logs "${name}"
  exit 1
fi

# The documentation is in the image (GH-3419), with the pages the Python stage of the build generated: the glossary, the API
# reference and the tables. The build fails where a generated page is missing (`docs` stage, `WD_DOCS_STRICT`); this asks the
# running image for one page of each, as Markdown, which the server reads from files of the build.
for page in data/parameters library/core data/provider/licenses data/provider/dwd/mosmix/elements; do
  curl -fsS --max-time 10 -D "${work}/headers.txt" -o "${work}/page.md" "${base}/docs/${page}.md" \
    || { echo "::error::/docs/${page}.md is not served"; docker logs "${name}"; exit 1; }
  # the app's shell answers 200 for any path it has no file for: only a Markdown file has this type
  if ! grep -qi '^content-type: text/markdown' "${work}/headers.txt"; then
    echo "::error::/docs/${page}.md is not served as text/markdown"
    cat "${work}/headers.txt"
    exit 1
  fi
  if grep -q "generated at build time" "${work}/page.md" || [ "$(wc -c < "${work}/page.md")" -lt 2000 ]; then
    echo "::error::/docs/${page}.md is a page without its generated text"
    head -c 1000 "${work}/page.md"
    exit 1
  fi
done
grep -q '^### temperature_air_mean_2m$' <(curl -fsS --max-time 10 "${base}/docs/data/parameters.md") \
  || { echo "::error::the parameter glossary of the image has no temperature_air_mean_2m"; exit 1; }
grep -q 'wetterdienst.core.interpolate.get_interpolated_df' <(curl -fsS --max-time 10 "${base}/docs/library/core.md") \
  || { echo "::error::the API reference of the image has no get_interpolated_df"; exit 1; }

# The HEALTHCHECK of the image (GH-3346): a platform that defines no check of its own routes by it.
status=none
deadline=$((SECONDS + 90))
while [ "${SECONDS}" -lt "${deadline}" ]; do
  status=$(docker inspect -f '{{.State.Health.Status}}' "${name}")
  [ "${status}" = healthy ] && break
  sleep 2
done

if [ "${status}" != healthy ]; then
  echo "::error::the container was '${status}', not healthy, within 90s"
  docker inspect -f '{{json .State.Health}}' "${name}"
  docker logs "${name}"
  exit 1
fi
echo "${image} is healthy"
