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
# Python 3.11 to 3.15 only: a runner outside that fails here, and wants a library of its own and the group left out
if [ "${flavor}" = "testing" ]; then
  uv sync --active --group eccodes-library --extra bufr --extra export --extra influxdb --extra interpolation --extra mcp --extra pdf --extra plotting --extra radar --extra radarplus --extra restapi --extra sql
fi
