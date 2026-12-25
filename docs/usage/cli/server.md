# Server and installation on the command line

Start the REST API, check a provider's key and find the cache.

## restapi

```bash
wetterdienst restapi
```

It listens on `http://127.0.0.1:7890` and needs the `restapi` extra. With the `mcp` extra it also serves
[MCP](../mcp.md) at `/mcp/v1`. See [Run it for others](../restapi/running.md) before you open it to a network.

<!-- options: restapi -->
<!-- parameters -->

- **`--listen`** · text · optional

  The address as `host:port` (default `127.0.0.1:7890`). `0.0.0.0` listens on every interface.

- **`--reload`** · true or false · default `false`

  Reload when a source file changes, for development.

<!-- /parameters -->
<!-- /options -->

## auth

Check whether the key for a provider is there and accepted. A network that needs none is fine without a request.

```bash
wetterdienst auth --provider=dwd --network=observation
```

```text
{
  "provider": "dwd",
  "network": "observation",
  "auth": false,
  "configured": true,
  "valid": true
}
```

`auth` says whether a key is needed, `configured` whether one is set, and `valid` whether the provider accepted it.
This is the only command that probes a provider, once, for a few seconds. It takes `--provider` and `--network`.

<details>
<summary>Reading <code>valid</code></summary>

- `false` also where no key is set.
- `null` where it could not be told: no network, a timeout, a rate limit or an outage.
- The exit code is `0` whatever `valid` is, so read the answer.

</details>

## cache

Prints the folder the downloads are cached in.

```bash
wetterdienst cache
```

## info

Prints the version, the authors and the project's links.

```bash
wetterdienst info
```
