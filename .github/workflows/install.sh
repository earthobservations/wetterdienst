#!/bin/bash

flavor=$1

if [[ -z "${flavor}" ]]; then
  echo "Missing option 'flavor', use 'testing'."
  exit 1
fi

echo "Installing package and requirements for ${flavor}"

set -e
set -x

if [ "${flavor}" = "testing" ]; then
  uv sync --active --group eccodes-library --extra bufr --extra export --extra influxdb --extra interpolation --extra mcp --extra pdf --extra plotting --extra radar --extra radarplus --extra restapi --extra sql
fi
