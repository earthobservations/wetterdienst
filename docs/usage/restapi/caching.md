# Caching

Six routes say how long an answer may be reused and how to ask whether it changed. No other route or error may be
kept: they send no cache header, or `no-store` (`/ready`, a 403 `charts-disabled`).

```bash
curl -sD - -o /dev/null "https://wetterdienst.eobs.org/api/v1/providers"
```

| Route | `Cache-Control` | `ETag` | `Last-Modified` |
| --- | --- | --- | --- |
| `coverage`, `providers`, `glossary` | `public, max-age=300` | yes | yes |
| `history` | `public, max-age=3600` | yes | no |
| `radar/frames` | `public, max-age=60` | yes | no |
| `radar/frame` with a `run` | `public, max-age=3600` | yes | no |
| `radar/frame` without | `public, max-age=60` | yes | no |

- Send the tag in `If-None-Match`; an unchanged answer is a **304** without a body.
- `values`, `interpolate` and `summarize` keep nothing: a window in the past is not stable either, as a provider revises
  its data. A client that wants a window cheap keeps it itself.

<details>
<summary>Why each route is as it is</summary>

- **`coverage`, `providers`, `glossary`** read nothing from a provider: they change with a release or with the server's
  settings. A deploy that changes one is seen after five minutes at the latest.
- **`history`** changes rarely, when the source does (a new sensor, a move), and the server reads its files at most
  every twelve hours. The source states no time, so there is no date to send.
- Only a `history` answer with rows and no warnings is kept: an empty one, or one that left ids out, may be a source
  that answered nothing for the moment. A `file-skipped` answer carries no `ETag`, and a missing listing is not cached.
  A listing that is cut short but not empty cannot be told from a whole one.
- **`radar/frames`**: the server holds DWD's list of runs for a minute, and a run comes every 5 minutes. An answer with
  `radar-stale` is not kept. **`radar/frame`**: the frame of a run never changes while DWD keeps it (about 48 hours);
  without a `run` a forecast frame is that of the newest run.
- **`stations`, `issues`**: the list changes with the provider's catalogue, which the server is not told about.
- **`values`, `interpolate`, `summarize`**, and the `ndjson` and `csv` streams: see above; a stream has no body to tag
  when the headers go out.
- **`alerts`, `storm-cells`** are live, **`auth`** probes a provider, **`version`** and **`settings`** describe the
  server.
- **`station-ids`** is a search over networks and is not tagged. **`kostra`**: DWD's tables are static (December 2022
  for
  2020, March 2020 for 2010R) and the server keeps them for a week, but the answer is not tagged.
- **`/health`** sends none, **`/ready`** sends `no-store`.

</details>

<details>
<summary>The ETag, the 304 and Last-Modified</summary>

- The tag is weak (`W/"..."`): it is of the body without `metadata.retrieved_at`, so two answers that differ only there
  have one tag. Licence, attribution, counts and warnings are in it. Another format or option is another URL with
  another
  tag; no route reads another request header, so there is no `Vary`.
- A 304 answers a `GET` whose `If-None-Match` lists the tag (a list, a strong form of the same value and `*` match
  too) or, without one, whose `If-Modified-Since` is not before `Last-Modified`.
- It carries `ETag`, `Cache-Control` and `Last-Modified` as the 200 does, and not the `X-Wetterdienst-*` headers. Your
  copy differs from a fresh one at most in its `retrieved_at`; for a fresh one, send no condition.
- `Last-Modified` of the catalogue is when the server last changed: the start of its process, or the change of its
  `.env`
  where later. It only moves forward. Behind several instances each has its own, so the worst case is a 200 in full.

</details>

<details>
<summary>What a 304 saves, and behind the web app</summary>

- It saves the transfer, not the work: the answer is built to be tagged. Measured on a loopback server, a request with
  the
  tag is answered with 309 bytes where the 200 is 73,835 bytes for `coverage` of `dwd/observation` (8.5 kB gzipped),
  135,285 with `pretty=true`, 19,850 for `providers` and 129,018 for the whole `glossary`, in the same 4 to 6 ms.
  `max-age` saves the request itself.
- The web app's `/api` proxy passes the cache headers on but not the client's conditions to the backend, so a
  revalidation
  there is answered with the 200 in full.

</details>
