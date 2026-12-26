---
file_format: mystnb
kernelspec:
  name: python3
---

# Exceptions and offline use

Every error of the library derives from `WetterdienstError`. Catch the class that says what to do:

| Class | Raised when | Also a |
| --- | --- | --- |
| `RequestError` | the request cannot be served as phrased and can be rephrased: an invalid parameter (`InvalidParameterError`), period, date, window or point, a region the station list does not have (`UnknownRegionError`; `NoRegionsError` for a network that has none), an output format nothing renders (`UnknownFormatError`, also a `KeyError`), or a station asked for by id that exists and has none of the requested parameters (`StationLacksParametersError`, `noaa/ghcn` daily) | `ValueError` |
| `NotFoundError` | what the request names does not exist: a provider, network, resolution or dataset (`MetadataNotFoundError`), station or forecast run | `LookupError` |
| `ConfigurationError` | this installation cannot serve it: a missing credential or optional package | |
| `UpstreamError` | the provider's side failed or sent what the parser does not expect: `MetaFileNotFoundError` (a description or meta file the provider does not publish; also a `FileNotFoundError`), `DownloadError` (`ProviderRateLimitError`: the provider answered 429 or the quota of the key is used up, retry later after `retry_after` seconds), `NoInternetError`, `StationListingIncompleteError` (a station is not found, and the lookup of the stations of `dwd/observation`, `dwd/derived` or `hungaromet/observation` went without a directory it may be in; `RegionListingIncompleteError` for a region, or a list without regions, that a skipped directory may hold) | |
| `ExportRefusedError` | a sink will not perform the export, for a reason the caller can act on | |

```python
from wetterdienst import RequestError, UpstreamError, WetterdienstError
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(parameters=["daily/kl"], start="2020-01-01", end="2020-01-02")

try:
    values = request.filter_by_station_id("01048").values().all()
except RequestError as e:
    print(f"rephrase the request: {e}")
except UpstreamError as e:
    print(f"the provider failed: {e}")
except WetterdienstError as e:
    print(f"wetterdienst refused: {e}")
```

Some bad arguments are still a plain `ValueError` or `KeyError`. An `except ValueError`, `OSError`,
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
# raises InvalidParameterError: daily/klx not found in DwdObservationMetadata: 'klx'. Did you mean 'kl'? ...
DwdObservationRequest(parameters=["daily/kl/temperature_air_mean_2m", "daily/klx"])
DwdObservationRequest(parameters=["daily/kl/temperature_air_mean_2m", "daily/klx"], on_unknown="warn")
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

Downloads are cached on disk. Find the directory:

```{code-cell}
from wetterdienst import Settings

Settings().cache_dir
```

or `wetterdienst cache` in a shell. Set `WD_CACHE_DIR` to move it. A directory that cannot be written to is replaced,
with one warning, by a temporary one for that process.

## Proxy and certificates

Downloads use fsspec and aiohttp, which may swallow proxy and SSL errors. Pass a proxy, a timeout, headers or a CA
bundle with `fsspec_client_kwargs` (`WD_FSSPEC_CLIENT_KWARGS`) and `use_certifi`: see [Settings](../settings.md#python).
