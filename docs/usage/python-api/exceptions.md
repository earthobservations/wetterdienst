---
file_format: mystnb
kernelspec:
  name: python3
---

# Exceptions and offline use

Every class of `wetterdienst.exceptions` derives from `WetterdienstError`. Catch the class that says what to do:

| Class | Raised when |
| --- | --- |
| `RequestError` | the request can be rephrased: an invalid parameter, period, date, window, point, region or output format. A `ValueError` too |
| `NotFoundError` | what you name does not exist: a provider, network, resolution, dataset, station or forecast run. A `LookupError` too |
| `ConfigurationError` | this installation cannot serve it: a missing credential or optional package |
| `UpstreamError` | the provider failed, or sent what cannot be read |
| `ExportRefusedError` | a target will not take the export, for a reason you can act on |

The subclasses you may want to catch, under the class they belong to.

**`RequestError`**

- `InvalidParameterError`: an [unknown parameter](#unknown-parameters)
- `UnknownRegionError`, `NoRegionsError`: [a region](select.md#by-region) the station list does not have, or a network
  without regions
- `UnknownFormatError` (also a `KeyError`): a format nothing renders
- `StationLacksParametersError`: a station asked for by id has none of the parameters (`noaa/ghcn` daily)

**`NotFoundError`**

- `MetadataNotFoundError`: an unknown resolution or dataset

**`UpstreamError`**

- `NoInternetError` (also an `OSError`): no network connection, see [Offline](#offline)
- `DownloadError`: a failed download
- `ProviderRateLimitError` (also a `DownloadError`): a 429 or a used-up quota, retry after `retry_after` seconds
- `MetaFileNotFoundError` (also a `FileNotFoundError`): a description file the provider does not publish
- `StationListingIncompleteError`: a station or region is not found, but a directory of the station list could not be
  read (`dwd/observation`, `dwd/derived`, `hungaromet/observation`)

```python
from wetterdienst import (
    RequestError,
    UpstreamError,
    WetterdienstError,
)
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

request = DwdObservationRequest(
    parameters=["daily/kl"], start="2020-01-01", end="2020-01-02"
)

try:
    values = request.filter_by_station_id("01048").values().all()
except RequestError as e:
    print(f"rephrase the request: {e}")
except UpstreamError as e:
    print(f"the provider failed: {e}")
except WetterdienstError as e:
    print(f"wetterdienst refused: {e}")
```

Some bad arguments are not a `WetterdienstError` yet: a plain `ValueError` or `KeyError`, a `TypeError` for a wrong
type (`start=2020`), and pydantic's `ValidationError` for bad `Options`. An `except ValueError`, `OSError`,
`FileNotFoundError` or `IndexError` that caught an error before still does.

<details>
<summary>Which built-in each class also is, and what the servers answer</summary>

- `InvalidEnumerationError` is a `RequestError` and a `ValueError`; `NoInternetError` an `UpstreamError` and an
  `OSError`; `IssueNotFoundError` (and `ProductOutOfSeasonError`, a product DWD publishes in one season only) a
  `NotFoundError` and an `IndexError`; `MissingDependencyError` a `ConfigurationError` and an `ImportError`;
  `CredentialRejectedError` (401 or 403 to your credential) a `ConfigurationError` and a `PermissionError`.
- The REST API, MCP and command line answer by class: `RequestError` 400 (exit 2), `NotFoundError` 404,
  `ConfigurationError` 501, `NoInternetError` and `ProviderRateLimitError` 503, other `UpstreamError` 502 (504 after
  a timeout), anything else 500. The body is on [REST errors](../restapi/errors.md).

</details>

## Unknown parameters

An unknown parameter is an `InvalidParameterError` naming every such entry, and no request is made. With
`on_unknown="warn"` they are logged and the others are requested:

```python
# daily/klx not found in DwdObservationMetadata: 'klx'.
# Did you mean 'kl'? ...
# raises InvalidParameterError
DwdObservationRequest(
    parameters=["daily/kl/temperature_air_mean_2m", "daily/klx"]
)
DwdObservationRequest(
    parameters=["daily/kl/temperature_air_mean_2m", "daily/klx"],
    on_unknown="warn",
)
```

If nothing resolves it is `NoParametersFoundError` with `on_unknown="warn"`, and `InvalidParameterError` without.
Catching `RequestError` covers both.

## Warnings

Something that did not stop the request, such as an unknown station id or stations outside the window, is mostly a
log line at level `WARNING` and an entry in the `warnings` of the result. Not every code is in both:
[Warning codes](../warnings.md) says where each is, and what to do about it.

## Offline

Without a network connection every request raises `NoInternetError`, not an empty result. A source that answered
badly (4xx, 5xx, a timeout) is a `DownloadError`, and a directory that is not there lists as empty.

```python
import polars as pl

from wetterdienst.exceptions import NoInternetError

try:
    df = request.all().df
except NoInternetError:
    df = pl.DataFrame()
```

## Cache

Downloads are cached on disk, by default in:

- Linux: `~/.cache/wetterdienst`
- macOS: `~/Library/Caches/wetterdienst`
- Windows: `%LOCALAPPDATA%\wetterdienst\wetterdienst\Cache`

On Linux and macOS, `$XDG_CACHE_HOME` moves it to `$XDG_CACHE_HOME/wetterdienst`.

`Settings().cache_dir`, or `wetterdienst cache` in a shell, says which one you have. Set `WD_CACHE_DIR` to move it. A
directory that cannot be written to is replaced, with one warning, by a temporary one for that process.

## Proxy and certificates

Downloads use fsspec and aiohttp, which may swallow proxy and SSL errors. Pass a proxy, a timeout, headers or a CA
bundle with `fsspec_client_kwargs` (`WD_FSSPEC_CLIENT_KWARGS`) and `use_certifi`: see [Settings](../settings/cache.md#proxy-and-certificates).
