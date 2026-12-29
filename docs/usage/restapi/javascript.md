# From JavaScript

The server sends no CORS headers, so a page on another site cannot call the API from the browser. Call it from your own
server (Node 18 or newer, Deno, Bun), or through a proxy that adds the headers. The samples are ES modules.

## One request

Ask with `fetch`. An error is a [problem](errors.md) with a `type` to branch on:

```js
const url = new URL("https://wetterdienst.eobs.org/api/v1/values");
url.search = new URLSearchParams({
  provider: "dwd",
  network: "observation",
  parameters: "daily/climate_summary/temperature_air_mean_2m",
  stations: "01048",
  timestamp: "2020-01-01/2020-01-07",
});

const response = await fetch(url);
if (!response.ok) {
  // application/problem+json
  const problem = await response.json();
  throw new Error(`${problem.status} ${problem.type}: ${problem.detail}`);
}
const { values } = await response.json();
console.log(values.length, values[0]);
```

## Retry when told to

A `429`, `502`, `503` or `504` says how many seconds to wait in `Retry-After`:

```js
async function get(url, tries = 3) {
  const response = await fetch(url);
  const seconds = Number(response.headers.get("Retry-After"));
  if (!response.ok && seconds && tries > 1) {
    await new Promise((resolve) => setTimeout(resolve, seconds * 1000));
    return get(url, tries - 1);
  }
  return response;
}

const response = await get(
  "https://wetterdienst.eobs.org/api/v1/stations?provider=dwd&network=observation&parameters=daily/kl&name=Leipzig",
);
console.log(response.status);
```

<details>
<summary>How long the wait can be</summary>

Usually half a minute. `upstream-quota-exhausted` passes on the wait of the data provider, which can be hours
([Errors](errors.md#statuses)). Give up, rather than sleep, where that is too long for you.

</details>

## Read a large answer line by line

Ask for [`format=ndjson`](streaming.md) and read the body as it arrives. A stream without its `end` line was cut short:

```js
const url = new URL("https://wetterdienst.eobs.org/api/v1/values");
url.search = new URLSearchParams({
  provider: "dwd",
  network: "observation",
  parameters: "daily/kl",
  stations: "01048,04411",
  timestamp: "2020",
  format: "ndjson",
});

const response = await fetch(url);
if (!response.ok) throw new Error((await response.json()).detail);

let buffer = "";
let rows = 0;
let ended = false;
for await (const text of response.body.pipeThrough(new TextDecoderStream())) {
  const lines = (buffer + text).split("\n");
  buffer = lines.pop();
  for (const line of lines) {
    const item = JSON.parse(line);
    if (item.error) throw new Error(item.error.detail);
    if (item.end) ended = true;
    else if (!item.metadata && !item.progress) rows += 1;
  }
}
if (!ended) throw new Error("the answer was cut short");
console.log(`${rows} rows`);
```

## The limits of a server

What one request may ask for differs between servers. `/api/v1/version` says ([Limits](limits.md)):

```js
const { limits } = await (await fetch("https://wetterdienst.eobs.org/api/v1/version")).json();
console.log(limits);
```
