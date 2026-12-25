#!/bin/bash

flavor=$1

if [[ -z "${flavor}" ]]; then
  echo "Missing option 'flavor', use 'testing'."
  exit 1
fi

echo "Installing package and requirements for ${flavor}"

set -e
set -x

# `eccodes-library` is the ecCodes library as a wheel (GH-4678), which exists for manylinux_2_28 and macOS 15+ and
# Python 3.11 to 3.15 only (Windows takes none: the group has a marker for it, and `eccodes` carries its own). A Linux
# or macOS runner outside that fails here, and wants a library of its own and the group left out
if [ "${flavor}" = "testing" ]; then
  uv sync --active --group eccodes-library --extra bufr --extra export --extra influxdb --extra interpolation --extra mcp --extra metrics --extra pdf --extra plotting --extra radar --extra radarplus --extra restapi --extra sql
fi

# every BUFR test skips where no library loads, and a skipped test is a green job: say so here instead
case "$(uname -s)" in
  Linux|Darwin)
    if [ "${flavor}" = "testing" ]; then
      uv run --active --no-sync python -c 'from wetterdienst.util.eccodes import bufr_is_available; assert bufr_is_available(), "no ecCodes library loads"'
    fi
    ;;
esac
