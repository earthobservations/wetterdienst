FROM python:3.15-slim-trixie@sha256:044d5bd747976e21f8bc4d746c3479b19a84bb8ae6261b802acdd26b29036c93 AS build

# the uv of .tool-versions, kept by hand: bump both with the digest of that release (Dependabot bumps only this)
COPY --from=ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff /uv /bin/

ENV UV_NO_DEV=1
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV UV_NO_EDITABLE=1
ENV UV_PROJECT_ENVIRONMENT=/usr/local

# Compiler and HDF5 headers: some dependencies have no wheel for Python 3.15 yet and are built
# from source (GH-2568); the slim image has neither
RUN apt-get update && \
    apt-get install -y --no-install-recommends build-essential libhdf5-dev pkg-config && \
    rm -rf /var/lib/apt/lists/*

# Set working directory for build
WORKDIR /app

# Copy dependency files
COPY uv.lock pyproject.toml ./

# Install the dependencies first, without the project (GH-2952): this layer depends on the two files
# above only, so a change in src/ leaves it cached and does not compile again the dependencies that
# have no wheel for Python 3.15 yet, h5py among them (GH-2568). The cache mount does not travel with
# the layer cache of the CI, the layer itself does.
RUN --mount=type=cache,id=uv,target=/root/.cache/uv \
    uv sync --frozen --active --no-install-project \
    --extra bufr --extra cratedb --extra duckdb --extra export --extra influxdb --extra interpolation --extra plotting --extra postgresql --extra radar --extra radarplus --extra restapi --extra mcp --extra metrics

# Copy source code
COPY src ./src
COPY README.md LICENSE.md NOTICE.md ./

# Install wetterdienst itself with all extras using uv
RUN --mount=type=cache,id=uv,target=/root/.cache/uv \
    uv sync --frozen --active \
    --extra bufr --extra cratedb --extra duckdb --extra export --extra influxdb --extra interpolation --extra plotting --extra postgresql --extra radar --extra radarplus --extra restapi --extra mcp --extra metrics

# Dev stage: editable install so uvicorn --reload picks up source changes.
# Installs the same extras and OS packages as the final stage for feature parity.
FROM python:3.15-slim-trixie@sha256:044d5bd747976e21f8bc4d746c3479b19a84bb8ae6261b802acdd26b29036c93 AS dev

# the uv of .tool-versions, kept by hand: bump both with the digest of that release (Dependabot bumps only this)
COPY --from=ghcr.io/astral-sh/uv:0.13.5@sha256:32a7bb39b496babbd997b0a39a4d66c126bdaf5661b302bf6f06abda8deca6ff /uv /bin/

ENV UV_NO_DEV=1
ENV UV_LINK_MODE=copy
ENV UV_PROJECT_ENVIRONMENT=/usr/local

# Install the ecCodes
# library (with its definitions, libeccodes-data) that the eccodes bindings of the `bufr` extra
# load to decode BUFR -- the lock installs the bindings only. The dev stage installs in place, so it
# also has the compiler and the HDF5 headers (which bring the HDF5 library h5py links to) that the
# build stage has
RUN apt-get update && \
    apt-get install -y --no-install-recommends libeccodes0 libeccodes-data \
    build-essential libhdf5-dev pkg-config && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY uv.lock pyproject.toml ./

# Dependencies before the source, as in the build stage (GH-2952)
RUN --mount=type=cache,id=uv,target=/root/.cache/uv \
    uv sync --frozen --active --no-install-project \
    --extra bufr --extra cratedb --extra duckdb --extra export --extra influxdb --extra interpolation --extra plotting --extra postgresql --extra radar --extra radarplus --extra restapi --extra mcp --extra metrics

COPY src ./src
COPY README.md LICENSE.md NOTICE.md ./

RUN --mount=type=cache,id=uv,target=/root/.cache/uv \
    uv sync --frozen --active \
    --extra bufr --extra cratedb --extra duckdb --extra export --extra influxdb --extra interpolation --extra plotting --extra postgresql --extra radar --extra radarplus --extra restapi --extra mcp --extra metrics

EXPOSE 7890
CMD ["wetterdienst", "restapi", "--listen", "0.0.0.0:7890", "--reload"]

# Final stage
FROM python:3.15-slim-trixie@sha256:044d5bd747976e21f8bc4d746c3479b19a84bb8ae6261b802acdd26b29036c93

# Install the ecCodes
# library (with its definitions, libeccodes-data) that the eccodes bindings of the `bufr` extra
# load to decode BUFR -- the lock installs the bindings only. libhdf5-310 and libhdf5-hl-310 are the
# HDF5 libraries that h5py, built from source in the build stage, links to
RUN apt-get update && \
    apt-get install -y --no-install-recommends libeccodes0 libeccodes-data \
    libhdf5-310 libhdf5-hl-310 && \
    rm -rf /var/lib/apt/lists/*

# Copy installed packages from build stage
COPY --from=build /usr/local/lib/python3.15/site-packages /usr/local/lib/python3.15/site-packages
COPY --from=build /usr/local/bin /usr/local/bin

# The cache of downloaded files is held to this size (GH-4904): over it the files used least recently go first, down to
# 90 %. About three times what the largest ordinary requests leave in it, which is 1.7 GB for a hundred stations of
# DWD's 10-minute air temperature (docs/web-app/run-your-own.md has the others). A request that downloads more than this,
# a hundred stations of NOAA's hourly files (about 8 GB), is answered whole, and its files go with the next pass that
# is about 5 minutes past their last use. `-e WD_CACHE_MAX_BYTES=0` takes the limit off; the library and the command line
# have none unless it is set.
ENV WD_CACHE_MAX_BYTES=5GiB

# Run unprivileged: the server parses what the network gives it, and draws every chart in its own process
# (vl-convert, no browser, GH-3238), so a flaw in either should not be root's (GH-2770).
# The home directory is where the cache goes, /home/wetterdienst/.cache/wetterdienst; a volume
# kept across runs is mounted there, or anywhere with WD_CACHE_DIR pointing to it. The directory
# is made here, with ~/.cache above it (matplotlib keeps its own there), owned by the
# user, so that a new named volume mounted there takes its owner
# (a volume that an earlier, root image filled keeps root as its owner: chown it to 10001 once, see
# docs/usage/docker.md; until then the cache is kept in a temporary directory, GH-2860)
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin wetterdienst && \
    install -d -o wetterdienst -g wetterdienst /home/wetterdienst/.cache /home/wetterdienst/.cache/wetterdienst
USER wetterdienst
WORKDIR /home/wetterdienst

# Expose port 7890
EXPOSE 7890

# `/health` answers as long as the server does and reads nothing else, from any Host (GH-3346). A platform
# that defines a health check of its own replaces this one; where it defines none (the default of some hosting
# platforms), this is what a proxy such as Traefik routes by: it sends traffic to containers that are healthy or
# have no health state. The probe is `wetterdienst.ui.healthcheck` (GH-4602), Python of the standard library, so the
# image has no curl, awk or shell for it. It asks the port the server listens on (some hosting platforms start it
# on 3000, the image on 7890), for a server on all interfaces or on loopback: it reads the listening TCP sockets of the
# container (state 0A in /proc/net/tcp and tcp6, the port is hex), tries them from the lowest port up,
# and is healthy when `/health` answers 2xx on any of them, so a socket of another process that
# is no HTTP server is skipped. A server bound to one container address is not reached as `localhost`,
# and a container that shares the network namespace of the host or of another container (--network
# host) lists the sockets of others: the probe is for a container that runs one server. With a URL it asks
# that one only (`python -P -m wetterdienst.ui.healthcheck http://localhost:3000/ready`), which is what a
# platform's command check can run. Each request has 3 s in all and a redirect is no answer of health. -P keeps the
# working directory, which the server's user can write to, off sys.path: no stray json.py there shadows the standard
# library of the probe. A cold start imports the dependencies,
# which took 9 s once on a laptop and 1.5 s after, so --start-period leaves a slow disk or a small CPU
# six times that before a failure counts, and --start-interval (Docker 25 and later) asks every second
# until the first answer.
HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --start-interval=1s --retries=3 \
    CMD ["python", "-P", "-m", "wetterdienst.ui.healthcheck"]

# Default command: start restapi on port 7890
CMD ["wetterdienst", "restapi", "--listen", "0.0.0.0:7890"]
