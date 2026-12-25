# Usage metrics

For who runs the REST API: it counts requests and MCP tool calls, Prometheus collects the numbers and
Grafana draws them. It is off by default, and comes with backend 0.210.0. The Docker image brings what it needs; a `pip` install gets it with the
`metrics` extra.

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

Give the server an address for the numbers. With `pip`, install the `metrics` extra first:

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

The published image has the client already, so setting the variable is all:

```bash
docker run --publish=7890:7890 --env WD_RESTAPI_METRICS_LISTEN=0.0.0.0:7891 ghcr.io/earthobservations/wetterdienst
```

`0.0.0.0` is every interface of the container: publish 7890 as before, and not 7891.

## Prometheus and Grafana

This compose file runs both next to the API. The API and Grafana are published, to this machine only; Prometheus and
port 7891 are not.

```yaml
services:
  backend:
    image: ghcr.io/earthobservations/wetterdienst
    environment:
      WD_RESTAPI_METRICS_LISTEN: 0.0.0.0:7891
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

<details>
<summary>The API in another compose project</summary>

Prometheus then has to share a network with the API. Make one once:

```bash
docker network create monitoring
```

Name it in the API's compose file, beside the variable above:

```yaml
services:
  backend:
    networks: [default, monitoring]

networks:
  monitoring:
    external: true
```

In the compose file of Prometheus, drop the `backend` service, put `prometheus` on `[default, monitoring]` and declare
`monitoring` as external in the same way. The target stays `backend:7891`. Whatever else is on that network can read the
numbers too.

</details>

## The dashboard

It shows requests over time, by endpoint and tool, by provider, errors, durations, refusals for a busy server, and the
load. A count over a time range is Prometheus' estimate from its samples, so it can be a little off from the number of
requests. Successes and the server's own failures (500, 502, 503 busy, 504) are counted from a start on; of any other
error, the first ones after a start can be missing.

## Privacy

The numbers hold nothing about a person, but **a public site has to name this collection in its privacy policy**.
