#!/bin/bash
# Starts a backend image and checks that it works: `wetterdienst info`, the BUFR bindings, and the
# HEALTHCHECK of the image on the port a start command listens on. One script for what `build_and_test` runs on
# the image it has built and what the `check` job of `docker-publish.yml` runs on the digest that was pushed,
# on each platform's own runner (GH-4951).
#
#   check-image-backend.sh <image> [<architecture>]
#
# <image> is anything `docker run` takes: a local tag, or `ghcr.io/...@sha256:...`. With an <architecture>
# (`amd64`, `arm64`) the script fails unless the image it has pulled is that one, so that a runner that quietly
# runs another platform is not taken for the one it was meant to check.

set -euo pipefail

image=${1:?usage: check-image-backend.sh <image> [<architecture>]}
expected_arch=${2:-}

if [ -n "${expected_arch}" ]; then
  # a local tag has nothing to pull
  docker image inspect "${image}" > /dev/null 2>&1 || docker pull --quiet "${image}" > /dev/null
  arch=$(docker image inspect --format '{{.Architecture}}' "${image}")
  if [ "${arch}" != "${expected_arch}" ]; then
    echo "::error::${image} is an ${arch} image, not ${expected_arch}"
    exit 1
  fi
fi

name="wd-health-$$"
# cleanup must not turn a passing run red, nor mask why a failing one failed
trap 'docker rm -f "${name}" > /dev/null 2>&1 || true' EXIT

docker run --rm "${image}" wetterdienst info

# the bindings of the `bufr` extra find an ecCodes library and its definitions, and pdbufr
# decodes a BUFR message with them (GH-2409). pyproj is imported after eccodes: should an
# eccodeslib wheel enter the lock, findlibs would load it ahead of the system library, and
# with findlibs 0.1.3 or older its bundled PROJ aborted such a process at exit
# (ecmwf/eckit#354, GH-2441). The floor on findlibs rules that out; this order is what
# would show it come back
docker run --rm -i "${image}" python - <<'PYTHON'
import eccodes
import pdbufr
import pyproj  # noqa: F401
from wetterdienst.util.eccodes import bufr_is_available

assert bufr_is_available()
sample = eccodes.codes_bufr_new_from_samples("BUFR4")
eccodes.codes_set_array(sample, "unexpandedDescriptors", [12101])  # airTemperature
eccodes.codes_set(sample, "airTemperature", 288.15)
eccodes.codes_set(sample, "pack", 1)
with open("/tmp/sample.bufr", "wb") as f:
    f.write(eccodes.codes_get_message(sample))
df = pdbufr.read_bufr("/tmp/sample.bufr", columns=("airTemperature",))
assert len(df) == 1 and abs(df["airTemperature"].iloc[0] - 288.15) < 1e-6, df
PYTHON

# The HEALTHCHECK finds the port the server listens on (GH-3346); production starts it on 3000, not on
# the image's 7890, and a platform that defines no check of its own routes by this one. Only a Linux
# container has the /proc/net tables it reads, so it is run here, with a start command on the other port.
docker run -d --name "${name}" "${image}" wetterdienst restapi --listen 0.0.0.0:3000 > /dev/null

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
