# Run an MCP server

The MCP server is served by the REST API, at the same address and port. There is no separate program and no `stdio`
server.

## Install and start

```bash
pip install "wetterdienst[mcp]"
wetterdienst restapi
```

The endpoint is then `http://localhost:7890/mcp/v1`. The [Docker image](../docker.md) has it, and the
[app](../../web-app/run-your-own.md) passes its own `/mcp/v1` on to the backend.

To check an instance, call `GET /api/version`. It says `mcp_enabled`, and where with `mcp_path` and `mcp_alias_path`
(both `null` without the extra). The app reads it before it offers an MCP configuration, so an instance without the extra
is never advertised.

Before you open a server to others, read [Run it for others](../restapi/running.md).

## Provider keys

Some networks need a key, which the server holds and the client does not: `WD_AUTH__AEMET`, `WD_AUTH__KNMI_EDR`,
`WD_AUTH__METNO_FROST` and `WD_AUTH__CEDA` (see [Settings](../settings.md)). Without one, a tool for that network answers
a [problem](../troubleshooting.md#credentials). The tool `auth` says whether the provider accepts the key.

## Stateless

The server keeps no session, so a request needs no earlier one: `tools/list` and `tools/call` work without
`initialize`.

<details>
<summary>The session header</summary>

The answer to `initialize` carries a fresh random `mcp-session-id`, for clients that expect one from a streamable-HTTP
server. The server neither stores nor checks it: a request with it, another or none is served alike, and none is unknown
(no 404). Clients of the `mcp` package send it back. It is no credential.

The two requests that belong to a session are answered with 405, as the specification allows: `DELETE` (end a session;
clients that send it on closing carry on) and `GET` (open a stream of messages from the server, which a server of tools has
none of; the `mcp` client, once it has an id, tries twice and gives up without an error). A tool's answer is one body and is
not streamed.

</details>

## Versioning

Configure `/mcp/v1`; it stays. A breaking change of a tool (its name, an argument, the answer) comes with `/mcp/v2`, and
`/mcp/v1` keeps the old tools for at least two minor releases, announced in the changelog. `/mcp` is an alias of the
current version and moves with it (it is not deprecated), so a client that must not move uses `/mcp/v1`. Until `/mcp/v2`
exists it is a 404. A new tool, an optional argument or a new member of an answer is not breaking. The instructions and descriptions
that a tool carries are written for assistants and improve without a new version. The
[Compatibility](../compatibility.md) page has the rules of every surface.

## Metrics

With [usage metrics](../metrics.md) on, each tool call is counted once.
