# Docker

The image `ghcr.io/earthobservations/wetterdienst` runs wetterdienst's REST API, MCP server and command line.

## Get the image

```bash
docker pull ghcr.io/earthobservations/wetterdienst
```

## Run it

Start the REST API and publish its port:

```bash
docker run -it --rm --publish=7890:7890 ghcr.io/earthobservations/wetterdienst
```

| Address | Answers |
| --- | --- |
| <http://localhost:7890> | the version and links to the reference, the MCP server and the documentation, as JSON |
| <http://localhost:7890/docs> | the reference of the [REST API](restapi.md), whose routes start with `/api/v1` |
| <http://localhost:7890/mcp/v1> | the [MCP server](mcp.md) |
| <http://localhost:7890/health> | whether the server runs |

Run a command of the command line:

```bash
docker run -it --rm ghcr.io/earthobservations/wetterdienst wetterdienst --version
```

The image has several of wetterdienst's extras installed, so most features work without installing anything more.

<details>
<summary>

#### The extras in the image

</summary>

- bufr
- cratedb
- duckdb
- export
- influxdb
- interpolation
- mcp
- metrics
- plotting
- postgresql
- radar
- radarplus
- restapi

`metrics` is in the image from 0.210.0.

</details>

<details>
<summary>

#### Start it with your own command

</summary>

The image listens on port 7890 when it is started without a command, as `wetterdienst restapi` does outside Docker.
To give the command yourself, write it after the image:

```bash
docker run -it --rm --publish=7890:7890 ghcr.io/earthobservations/wetterdienst wetterdienst restapi --listen 0.0.0.0:7890
```

</details>

<details>
<summary>

#### Images up to 0.158.0 listened on port 3000

</summary>

A deployment that mapped `3000:3000` has to map `3000:7890` to keep its host port (or move to `7890:7890`), and a
health check or proxy that asks the container for port 3000 asks for 7890.

</details>

The app has an image of its own, `ghcr.io/earthobservations/wetterdienst-app`, see [Web app](../web-app/run-your-own.md).

### Charts over the REST API

The REST API answers no chart (`format=png`, `html`, `svg` and the like) until it is told to. Start the container with
`--env WD_RESTAPI_PLOTTING=true` where you want them, see [Charts](restapi/charts.md). The command line inside the image
draws them either way.

<details>
<summary>

#### Why charts are off

</summary>

A chart takes the server's time and memory (about 11 s and 1.3 GB for one of 100,000 points), so
`WD_RESTAPI_PLOTTING` is off by default and such a request is a 403 `charts-disabled`.

</details>

### Health check

The image has a `HEALTHCHECK` that asks `/health`, and `docker ps` shows the container as `healthy` or `unhealthy`.

- It asks every 30 seconds. During the first 60 seconds, until the first answer, it asks every second (Docker 25 or
  later).
- It follows the port the server listens on: 7890 by default, 3000 where a start command says so.
- It needs a server listening on all interfaces or on loopback, in a container that runs one server.

<details>
<summary>

#### How the probe finds the server, and when it does not

</summary>

It looks for the listening TCP sockets of the container and is healthy when `/health` answers on one of them. A server
bound to one container address is not reached that way.

The probe is meant for a container that runs one server, not one that shares the network namespace of the host or of
another container (`--network host`).

</details>

<details>
<summary>

#### Run the probe yourself, for a platform's command check

</summary>

The probe is a module of the package, `python -P -m wetterdienst.ui.healthcheck [URL]`, which the image runs without an
argument.

- It exits 0 when `/health` answers 2xx on one of the listening ports (lowest first, 3 seconds each in all) and 1
  otherwise, and prints nothing on success.
- A redirect is no answer of health (as for `curl --fail` without `-L`): only a 2xx of the URL itself counts.
- `-P` keeps the working directory, which the server's user can write to, off `sys.path`, so that a stray `json.py`
  there cannot shadow the standard library of the probe.
- With an `http` or `https` URL it asks that URL only, so it also serves where you want another path or a fixed port.

The image has no curl: it was installed for the health check only, and the probe needs nothing but Python. A platform's
command check that used to run curl in the container runs the probe instead.

Some hosting platforms accept only letters, digits, spaces and `- _ . / : = @ , +` in such a command, which this passes
(a `python -c` one-liner does not):

```text
python -P -m wetterdienst.ui.healthcheck http://localhost:7890/health
```

</details>

<details>
<summary>

#### `/health` or `/ready`

</summary>

The image's check stays on `/health` on purpose: it asks whether the process answers, and an unhealthy container is one
a platform restarts or stops routing to.

`/ready` is the other question, whether the server can serve data (its settings are valid and the library can cache and
download at all, see [Health and readiness](restapi/server.md#health-and-readiness)). It is for a platform that keeps
the two apart, such as the readiness probe of Kubernetes.

A platform that has only one check and routes by it (Traefik with the image's check) would take the whole instance out
for a fault that a restart does not mend, such as a `.env` edited into an invalid setting. So point it at `/ready` only
when that is what you want. An unwritable cache volume is not such a fault: the cache falls back to a temporary
directory and requests work.

To ask `/ready` in a Compose file:

```yaml
services:
  backend:
    image: ghcr.io/earthobservations/wetterdienst
    healthcheck:
      test: ["CMD", "python", "-P", "-m", "wetterdienst.ui.healthcheck", "http://localhost:7890/ready"]
      interval: 30s
      timeout: 10s
      retries: 3
```

</details>

<details>
<summary>

#### A platform's own check, and switching the image's off

</summary>

When a platform defines a health check of its own, it replaces the image's. Where it defines none (the default of some
hosting platforms), the image's check is what a proxy such as Traefik routes by: it sends traffic only to containers
that are healthy or have no health state.

`docker run --no-healthcheck` or, in a Compose file, `healthcheck: { disable: true }` switches the image's check off.

</details>

## Verify the image

You can check what built a release image (releases built after these were introduced):

- **Manifest list:** a build provenance, signed through Sigstore with the GitHub Actions identity of the workflow that
  pushed it.
- **Each platform:** a BuildKit provenance and an SBOM.

```bash
gh attestation verify oci://ghcr.io/earthobservations/wetterdienst:<version> --repo earthobservations/wetterdienst
docker buildx imagetools inspect ghcr.io/earthobservations/wetterdienst:<version> --format '{{json .SBOM}}'
```

The same holds for `ghcr.io/earthobservations/wetterdienst-app`. What each attestation covers, and the check of the
PyPI wheel, is in the [security policy](https://github.com/earthobservations/wetterdienst/blob/main/.github/SECURITY.md#release-provenance).

## Docker Compose

`compose.yml` of the repository builds the development images.

| Command | Serves |
| --- | --- |
| `docker compose --profile backend up` | the API on <http://localhost:7890> |
| `docker compose --profile app up` | the app on <http://localhost:4000> |
| `docker compose --profile full up` | both, the app asking the backend at `http://backend:7890/api` on the compose network (`NUXT_API_BASE`) |

The host ports are the container's own, 7890 and 4000. Both are published on `127.0.0.1` only, so the API and the app (a
development server with Nuxt DevTools) answer on the machine that runs compose and not on its network.

To reach them from another machine, set `WETTERDIENST_BIND_HOST` to the address to listen on, in the shell or in the
`.env` of the repository (`WETTERDIENST_BIND_HOST=0.0.0.0` is every interface; the default is `127.0.0.1`):

```bash
WETTERDIENST_BIND_HOST=0.0.0.0 docker compose --profile full up
```

The services reach each other by name on the compose network, which this does not change. To publish one on another host
port, give it in a `compose.override.yml` rather than in `compose.yml`, such as
`ports: !override ["127.0.0.1:3000:7890"]` (without the address it is published on every interface).

## User and cache

The image runs as the unprivileged user `wetterdienst` (uid 10001), whose cache is
`/home/wetterdienst/.cache/wetterdienst`.

- **Keep the cache across runs:** mount a volume there, or mount it anywhere and point `WD_CACHE_DIR` to it. It has to
  be writable by uid 10001.
- **Size:** the image holds the cache to 5 GiB (`WD_CACHE_MAX_BYTES`: the files used least recently go first).
  `-e WD_CACHE_MAX_BYTES=20GiB` changes it and `-e WD_CACHE_MAX_BYTES=0` takes it off, see
  [Cache size](settings/cache.md#cache-size).

```bash
docker run -it --rm --publish=7890:7890 --volume wetterdienst-cache:/home/wetterdienst/.cache/wetterdienst ghcr.io/earthobservations/wetterdienst wetterdienst restapi --listen 0.0.0.0:7890
```

### Upgrading from an image that ran as root

A volume or host directory that an earlier run as root filled (any image before 0.148.0) keeps its owner, and the user
cannot write to it. The container cannot repair that itself: a user that is not root cannot change the owner of a mount.
Fix the volume once, on the host:

```bash
docker run --rm --user 0 --volume wetterdienst-cache:/c ghcr.io/earthobservations/wetterdienst chown -R 10001:10001 /c
```

or, if the cache is not worth keeping, remove the volume (`docker volume rm wetterdienst-cache`) and let the next run
create it anew. Mounted at `/home/wetterdienst/.cache/wetterdienst`, a new volume is owned by the user; mounted
elsewhere it is owned by root, and needs the `chown` as well.

<details>
<summary>

#### What happens without the fix

</summary>

Wetterdienst warns once, naming the directory and the reason (for the cache database,
`attempt to write a readonly database`), and keeps its cache in a temporary directory instead. Requests then work, but
nothing is kept across runs.

</details>
