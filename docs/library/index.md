# Library

The Python API reference. It is generated from the docstrings of the code, so it is as current as the release it is
built from; the pages that explain how to use the library are the [Python API](../usage/python-api.md) in the Reference, and
the guides ([Python Examples](../usage/python-examples.md), [Interpolation & Summary](../usage/interpolation.md),
[Export](../usage/export.md) and others); [Choose your surface](../usage/index.md) says where to start.

- [API](api.md): the request class of every provider and network, with its parameters, resolutions and periods.
- [Core](core.md): the classes every provider shares: requests, values, results, metadata, export, charts, settings,
  options, interpolation and the station search.
- [Machinery](machinery.md): the readers the library uses inside, such as that of the DWD MOSMIX files.

```{toctree}
:hidden:

api.md
machinery.md
core.md
```
