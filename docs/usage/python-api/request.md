---
file_format: mystnb
kernelspec:
  name: python3
---

# Build a request

A request says what to read: the provider and network (its class), the parameters, and usually a time window.

## Providers and networks

Import the class of a network, or look it up by name:

```{code-cell}
from wetterdienst import Wetterdienst

Wetterdienst.resolve("dwd", "observation")
```

`Wetterdienst.discover()` lists every provider and network, without downloading anything:

```{code-cell}
Wetterdienst.discover()["dwd"]["observation"]
```

| Key | Meaning |
| --- | --- |
| `name_short`, `country`, `url` | the provider, and where it publishes the data |
| `kind` | `observation`, `forecast` or `derived` (stations and values), or `radar`, `alerts`, `storm_cells` |
| `scope` | how far the network reaches: `global`, `national` or `regional` |
| `auth`, `configured` | whether it needs a key, and whether you have set one |
| `date_required` | whether some of its datasets need `start` and `end` |

Whether a provider accepts your key takes a request to it: `Wetterdienst.is_valid(Wetterdienst.resolve("aemet",
"observation"))`.

`dwd/radar`, `dwd/alerts` and `dwd/storm_cells` have no stations. Get them with
`Wetterdienst.resolve_standalone("dwd", "radar")`; `resolve` refuses them with an `ApiNotFoundError`. The
heavy-rainfall statistics [KOSTRA](../../data/provider/dwd/kostra/index.md) are in neither lookup: import
`DwdKostraRequest` from `wetterdienst.provider.dwd.kostra`.

The data of each provider is described under [Data](../../data/overview.md).

## Parameters of a network

`discover()` of a request class lists what you can ask for. Narrow it with `resolutions` and `datasets`:

```{code-cell}
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

found = DwdObservationRequest.discover(
    resolutions="daily", datasets="kl"
)
dataset = found["daily"]["datasets"]["climate_summary"]
[parameter["name"] for parameter in dataset["parameters"]]
```

A resolution or dataset the network does not have is a `MetadataNotFoundError` that lists the ones it has. A
dataset is looked for in the resolutions you ask for. The forms of a name in `parameters` are on the
[start page](../python-api.md#name-your-parameters).

## Time window

`start` and `end` are an ISO 8601 string, a `date` or a `datetime`. Listing stations needs neither. Some datasets
need both to read values (`date_required`, for example those of MET Norway Frost or the WSV gauges): without them
`stations.values()` raises `DateRequiredError`, a `ValueError`.

| You write | It means |
| --- | --- |
| `start="2026-01-01", end="2026-01-31"` | all of January: a day, month or year is its whole span |
| `end="2026-01"` | from a `start`, up to the last instant of January |
| `start="2026-01-31"` alone, or `end=` alone | that day, month or year, not everything after or before it |
| `end="2026-01-31T00:00"`, or a `datetime` | that instant and no more |

Times are UTC. A year as a number (`start=2020`) is a `TypeError`. A string that is none of these forms, such as the
interval `"2020-05/2020-07"`, is an `InvalidTimeIntervalError`: pass the two bounds.

## Periods

Some providers publish a dataset in releases: `historical`, `recent`, `now` or `future`. `periods` picks them, as a
list of strings or of `Period` members:

```python
from wetterdienst import Period

DwdObservationRequest(parameters=["daily/kl"], periods=["recent"])
DwdObservationRequest(
    parameters=["daily/kl"],
    periods=[Period.HISTORICAL, Period.RECENT],
)
```

A single period can also be given as a string:

```python
DwdObservationRequest(parameters=["daily/kl"], periods="recent")
```

You rarely need it. Only DWD observation, DWD derived, DWD phenology and HungaroMet read just the periods asked
for, also inside a window. Other networks with several periods read them all and warn `period-not-narrowing`. Left
out, DWD observation, DWD phenology and HungaroMet take the periods that hold your window, and other providers take
every period the datasets publish.

A value that is no period is an `InvalidEnumerationError` (`foo could not be parsed from Period. Valid values:
historical, recent, now, future`). Periods that none of the requested datasets publishes are a `NoPeriodsFoundError`
naming the ones they have; if only some are not published, they are skipped with a `period-not-published`
[warning](../warnings.md). Both errors are a `RequestError`.

## Options

How the answer looks (long or wide, units, which stations are skipped) is in the `options` of a request:

```python
from wetterdienst import Options

# or options={"shape": "wide"}
DwdObservationRequest(
    parameters=["daily/kl"], options=Options(shape="wide")
)
```

All options and the settings of the installation are on [Settings](../settings.md). Every argument of a request is
keyword-only.
