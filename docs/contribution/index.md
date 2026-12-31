# Contribution

How to work on wetterdienst: set up a machine, understand how the library is put together, add a provider and write
these pages. The short paths:

| You want to | Go to |
| --- | --- |
| set up a machine | [Acquire sources and prerequisites](development.md#acquire-sources-and-prerequisites) |
| run the tests, update a snapshot | [Run tests](development.md#run-tests), [The contract snapshots](development.md#the-contract-snapshots) |
| get a pull request landed | [Contributing](development.md#contributing) |
| add a provider or network | [Services](services.md) |

All pages:

- [Development sandbox](development.md): set up a machine, run the tests, the contract snapshots and the images.
- [Architecture](architecture.md): how a request turns into a result, what a provider hands over and how the command
  line, the REST API and the MCP server sit on top.
- [Services](services.md): the steps of adding a new provider or network.
- [Timestamps in the providers' code](time-stamps.md): what the readers do around the stamps of each provider.
- [Writing the documentation](documentation.md): how the pages are organised, what a test checks and the conventions.
- [MCP benchmark](mcp-benchmark.md): the manual benchmark of whether a model reaches an answer with the MCP server's
  tools.

```{toctree}
:maxdepth: 1
:hidden:

development.md
architecture.md
services.md
documentation.md
time-stamps.md
mcp-benchmark.md
```
