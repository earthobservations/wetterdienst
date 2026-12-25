# Usage metrics

An add-on for who runs the REST API: it counts requests and MCP tool calls, Prometheus collects the numbers and
Grafana draws them. It is off by default, and neither the package nor the Docker image brings it.

## What is counted

The server keeps counts, never single requests.

| Metric (`wetterdienst_` in front) | Labels | What it says |
| --- | --- | --- |
| `requests_total` | `route`, `method`, `status`, `problem` | HTTP requests answered |
| `request_duration_seconds` | `route` | how long they took, in 6 buckets up to 60 s |
| `tool_calls_total` | `tool`, `status`, `problem` | MCP tool calls, refused ones included |
| `tool_call_duration_seconds` | `tool` | how long they took |
| `provider_requests_total` | `provider`, `network`, `surface` (`rest`, `mcp`) | which data is asked for |
| `requests_in_progress`, `requests_waiting_for_rows`, `rows_in_flight` | none | the load right now |

No label holds a client address, a user agent, a query string, a station id, a coordinate or a name. A caller cannot
make up a label value either: anything that is not a known route, method, tool, provider or network is `other`.

<details>
<summary>How requests are counted</summary>

- `/api/...` counts as `/api/v1/...`, and `/mcp` as `/mcp/v1`.
- A request with a `provider` and no `network` has `none` for the network; one without a `provider` has `none` for both.
- A tool call is one `tool_calls_total`. The request the tool makes inside the server is not counted again; the
  client's own `POST /mcp` is an HTTP request like any other.
- `problem` is the last part of the error's `type` (see [Errors](restapi/errors.md)), `none` for a success. A tool
  call that fails before it reaches the API is `tool-refused`; one that fails after it is `tool-failed`.
- A client that left before the answer is `client-left`, with the `status` `none`; a tool call that its client gave
  up is `cancelled`.
- `server-busy` refusals are the requests and tool calls with that `problem`.
- A stream that fails after it began counts as the `200` it started with.
- The health probes count too (`/health`, `/ready`); the dashboard leaves them out.
- `wetterdienst mcp`, the server on stdio, is not counted.

</details>

<details>
<summary>How many series this is</summary>

About 250 right after a start and several hundred in use. After every route, method, provider, network and tool was
sent bad input once, a server had about 1,050. The fixed label values bound it below 10,000, in the loosest count.

</details>

## Turn it on

Install the `metrics` extra and give the server an address for the numbers:

```bash
pip install "wetterdienst[restapi,mcp,metrics]"
WD_RESTAPI_METRICS_LISTEN=127.0.0.1:7891 wetterdienst restapi
curl http://127.0.0.1:7891/metrics
```

- Without the variable nothing is counted, whether or not the extra is installed.
- With the variable and without the extra, the server does not start and says what to install.
- The numbers are **only** on that port. No path under `/api` or `/mcp` serves them.
- The port has no login. Bind it to `127.0.0.1`, or in a container to a network that only Prometheus shares, and never
  publish it. Bound to `127.0.0.1` it answers to loopback names only.
- Give it a port of its own: `wetterdienst restapi` does not start with the port of the API.
- The counts are those of one process and start from zero with it. Run one worker: a second one finds the port taken
  and the server does not start.

## In Docker

Add the client on top of the published image:

```dockerfile
FROM ghcr.io/earthobservations/wetterdienst:<version>
USER root
RUN python -m pip install --no-cache-dir "wetterdienst[metrics]"
USER wetterdienst
EXPOSE 7890
ENV WD_RESTAPI_METRICS_LISTEN=0.0.0.0:7891
```

`<version>` is a release that has this page. `0.0.0.0` is every interface of the container: publish 7890 as before,
and not 7891.

## Prometheus and Grafana

This compose file runs both next to the API. The API and Grafana are published, to this machine only; Prometheus and
port 7891 are not.

```yaml
services:
  backend:
    build: .  # the Dockerfile above
    ports: ["127.0.0.1:7890:7890"]

  prometheus:
    image: prom/prometheus
    command:
      - --config.file=/etc/prometheus/prometheus.yml
      - --storage.tsdb.path=/prometheus
      - --storage.tsdb.retention.time=90d
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml:ro
      - prometheus-data:/prometheus

  grafana:
    image: grafana/grafana
    environment:
      GF_SECURITY_ADMIN_PASSWORD: ${GRAFANA_PASSWORD:?}
    ports: ["127.0.0.1:3001:3000"]
    volumes:
      - grafana-data:/var/lib/grafana

volumes:
  prometheus-data:
  grafana-data:
```

`prometheus.yml`, beside it:

```yaml
scrape_configs:
  - job_name: wetterdienst
    scrape_interval: 15s
    static_configs:
      - targets: ["backend:7891"]
```

Then, in Grafana (<http://localhost:3001>, user `admin`):

1. **Connections → Data sources → Add**, choose Prometheus, URL `http://prometheus:9090`.
2. **Dashboards → New → Import**, upload
   [`wetterdienst-dashboard.json`](https://github.com/earthobservations/wetterdienst/blob/main/docker/grafana/wetterdienst-dashboard.json).

**Login.** Grafana asks for one as long as anonymous access stays off, which is its default. Set the password before
the first start, and serve Grafana over HTTPS if it is reachable from outside.

**Retention.** Prometheus keeps 15 days unless told otherwise; the file above keeps 90. At 1,000 series and one scrape
every 15 s that is about 1 GB of disk at most.

## Coolify

The API stays the resource it is; Prometheus and Grafana are a second one.

1. **API:** deploy the Dockerfile above (**+ New → Dockerfile**, no Git needed). Check that **Ports Exposes** is
   `7890` and that there is no port mapping for `7891`. Set your domain and variables as before.
2. **Name:** give the API a fixed name the other resource can reach, a **network alias** such as `wetterdienst-api`
   in its network settings.
3. **Prometheus and Grafana:** **+ New → Docker Compose Empty** with the file above, without the `backend` service and
   the `ports`. Add a domain for `grafana`, port `3000`, and set `GRAFANA_PASSWORD`.
4. **Connect:** in the new resource turn on **Connect To Predefined Network**, and use `wetterdienst-api:7891` as the
   target.
5. Deploy both, and check in Grafana that the query `up{job="wetterdienst"}` gives 1.

<details>
<summary>The <code>prometheus.yml</code> in a pasted compose file</summary>

Coolify can write the file from the compose file itself:

```yaml
    volumes:
      - type: bind
        source: ./prometheus.yml
        target: /etc/prometheus/prometheus.yml
        content: |
          scrape_configs:
            - job_name: wetterdienst
              scrape_interval: 15s
              static_configs:
                - targets: ["wetterdienst-api:7891"]
      - prometheus-data:/prometheus
```

</details>

<details>
<summary>What was not checked</summary>

These steps follow Coolify's documentation
([Dockerfile](https://coolify.io/docs/applications/build-packs/dockerfile),
[Docker Compose](https://coolify.io/docs/knowledge-base/docker/compose),
[networking](https://coolify.io/docs/core/networking-in-coolify)) and have **not been run** on a Coolify server. The
documentation mentions network aliases without saying where the field is. On Coolify's shared network, other resources
of the same server can read the numbers too.

</details>

## The dashboard

It shows requests over time, by endpoint and tool, by provider, errors, durations, refusals for a busy server, and the
load. A count over a time range is Prometheus' estimate from its samples, so it can be a little off from the number of
requests. Successes and the server's own failures (500, 502, 503 busy, 504) are counted from a start on; of any other
error, the first ones after a start can be missing.

## Privacy

The numbers hold nothing about a person, but **a public site has to name this collection in its privacy policy**.
