# Plausibility checks

Weather services sometimes publish values that cannot be right, such as 4021 °C for a daily maximum. wetterdienst checks the values it reads. By default it removes the ones that cannot be right and only marks the doubtful ones.

Each check runs in one of two modes, which [you can change](#setting-the-modes):

- **hard** removes: the value is null and the number the source wrote stays in `quality_flags` as
  `rejected:<check>,raw:<number>` (the check `floor` sets its floor, 0, instead).
  Rows without a value are left out of an answer unless you ask for `drop_nulls=False`.
- **soft** marks: the value is kept and `quality_flags` says `suspect:<check>`.

In a forecast a check only marks, whatever mode you set. The exceptions are `floor` and `limits`, which keep
their mode.

<details>
<summary>Forecasts, the codes a source documents, and who judges</summary>

Some numbers a source publishes are no readings, though they are no code: 4021 °C for a daily maximum, 1093.3 hPa at a station at sea level, a sensor that held one value for a month, a road surface 30 K above the air at night. A check that finds one judges it, and what happens to the value is yours to choose, **per kind of check**.

The judging is the core's, not the reader's: a reader decodes what its source writes as a code and hands the numbers over in the source's unit, and the library judges them all in one place, in one unit per quantity ([how](plausibility/judging.md#how-the-core-judges)).

There is no mode that skips a check. A soft check already keeps the value, and the flag keeps the judgement visible.

**A forecast is judged soft, but for two checks.**

A network whose metadata `kind` is `forecast` (what `coverage` reports: `dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`, and any provider that declares one) has every check soft but two, **whatever mode is set**: the default, `hard` given by `Options`, `--plausibility-range=hard`, `plausibility_range=hard` of the REST API or `WD_TS_PLAUSIBILITY` in the environment.

A forecast is the output of a model and no reading, so a value that a check finds (ICON's 394.92 mm of rain in an hour at 83827 Foz do Iguaçu, above the 350 mm of the table) is kept and flagged `suspect:range`, and never nulled; a caller who sets `hard` on a forecast and finds nothing nulled sees this rule at work, and the answer is not a missing check.

There are two exceptions, which keep the mode they were given, hard by default. `floor` does not reject: it sets the model's small negative to the floor of its quantity (0.0) and keeps the number as `rejected:floor,raw:<number>`.

[`limits`](#bounds-of-your-own-limits) are bounds you wrote for a parameter, so you have said what is to go: a forecast value outside them is null as `rejected:limits,raw:<number>`, or flagged `suspect:limits` where you set the mode soft. The networks are told by their `kind`, not by a list, so a new forecast network is judged so from its metadata. An observation or derived network in `hard` mode still nulls.

A check judges. What a source **documents** is no judgement and has no mode: `-999`, `---`, `NaN`, AEMET's `Ip` trace,
FMI's `-1.0` for no snow, a direction of 0 beside a speed of 0 (a calm), the `-0.1` trace of DMI. These are the source's
meanings, not ours, and a soft `-999` would return -999 as a number. They are decoded as before, with `raw:` alone, in
both modes ([special values](special_values.md)).

The tests hold these pages to the code: `tests/test_docs_plausibility.py` compares the tables of these two pages with what the core is
told to judge (its tables and the rules the providers hand it), and `tests/provider/test_plausibility_modes.py` runs
every stubbed source with every check soft.

</details>

## The checks

| check | judges | default |
| --- | --- | --- |
| `range` | a reading outside the physical range of its parameter | hard |
| `elevation` | a station pressure that cannot be at the station's elevation | hard |
| `stuck` | a sensor that held one value for too long | **soft** |
| `step` | a jump, or a spike away and back, beyond what the weather does | **soft** |
| `relations` | two readings of one row that contradict each other, or more sunshine than the day | **soft** |
| `consistency` | a reading that breaks a provider's own rule | hard |
| `floor` | a model value a little below the floor of its quantity | hard |
| `limits` | a reading outside the bounds you set | hard |
| `source` | a value the source itself marks as erroneous or doubtful | **soft** |

`limits` judges nothing until you set [bounds of your own](#bounds-of-your-own-limits). [How each check judges](plausibility/judging.md) has each rule, its limits and the evidence.

## What you see in `quality_flags`

`rejected:` and `suspect:` sit after the source's own flags and before `raw:`, which stays the last token.

Some examples of `quality_flags`:

- `3,suspect:range`: soft, so the value is kept
- `3,rejected:range,raw:4021`: hard, so the value is null
- `3,raw:-999`: a missing-value code of the source; null, or the documented meaning
- `X,measurement:T,source:0,suspect:source`: the source's own verdict, soft; kept
- `10,suspect:relations`: a relation, soft; both readings of the pair are kept

<details>
<summary>More cases, several checks on one value, REST warnings and selecting rows by flag</summary>

- `suspect:range+stuck`: several checks, soft; kept
- `rejected:range+stuck,raw:4021`: several checks, hard; null
- `3,rejected:relations,raw:4.9`: a relation, hard; both readings of the pair are null
- `Suspect,rejected:source,raw:0.359`: the source's own verdict, hard; null. Where a source has a milder and a
  stronger mark, the milder one stays `suspect:source` even in hard
  ([which](plausibility/judging.md#the-sources-own-verdict-source))

How they are put together:

- One token per kind, the checks joined with `+` in alphabetical order. A value that a hard check nulled carries the
  hard checks alone: it is null, and `rejected:` says why. A value that only soft checks found is `suspect:` of all of
  them. The one exception is a hard `floor`, which keeps the value (as 0.0): a soft check that also finds it comes
  first, `suspect:limits,rejected:floor,raw:-0.02`.
- A soft verdict has no `raw:` of its own: the value is the number the source wrote, after the unit conversion as any
  other (beside a hard `floor` it is the floor, 0.0).
- The outcome is in the token and not only in the options, because an exported file does not carry the options it was
  made with. `raw:` alone is the source's own code; `rejected:` before it is our judgement.

A REST answer tells the two apart in its `warnings` ([REST API](../usage/restapi.md)): `missing-value-marker` counts the nulls that carry a code the source wrote (`raw:` alone; a calm wind direction is told by `calm-wind-direction`), `rejected-by-plausibility` the nulls a hard check made (`rejected:` before `raw:`), with the count per check in its message.

Both messages say at which stations the nulls are: the first few with their count, then how many more. A value that two checks rejected is one value, told under both. A soft check keeps the value and raises no warning, and neither does the `floor` check, whose value is the floor and not null.

```python
import polars as pl

from wetterdienst import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["hourly/moisture/pressure_air_site"],
    start="2024-01-01",
    end="2024-01-31",
    options=Options(drop_nulls=False),  # keep the rows a hard check made null
)
values = request.filter_by_station_id("01048").values().all()

flags = pl.col("quality_flags")

# the numbers a hard check rejected (the value is null)
rejected = values.df.filter(flags.str.contains(r"(^|,)rejected:"))
# the check that rejected each, and the number the source wrote
rejected.select(
    flags.str.extract(r"rejected:([a-z+]+)", 1).alias("checks"),
    flags.str.extract(r"raw:([^,]*)$", 1).alias("number"),
)

# the values a soft check kept, and those of one check
suspect = values.df.filter(flags.str.contains(r"(^|,)suspect:"))
stuck = values.df.filter(flags.str.contains(r"(^|,)suspect:([a-z+]*\+)?stuck"))

# the codes the source documents, which no check judged: `raw:` with no `rejected:` before it
codes = values.df.filter(flags.str.contains(r"(^|,)raw:") & ~flags.str.contains(r"(^|,)rejected:"))

# only the values no check doubts
clean = values.df.filter(~flags.str.contains(r"(^|,)(suspect|rejected):").fill_null(value=False))
```

</details>

## Soft mode and the rest of the request

- Interpolation and summary always leave out a `suspect` value.
- `min_coverage` counts a station by its unflagged values alone.
- `drop_nulls=True` drops the rows a hard check rejected; a row with a `suspect` value stays.

<details>
<summary>What this changes for a station, the wide shape and units</summary>

- **Interpolation and summary** always leave out a `suspect` value, whatever the mode: a number a check
  finds implausible has no place in a weighted mean, or a nearest station's answer. The mode changes only what a station's own values show. The values stay rows with no value, as a
  rejected one does.

- **`min_coverage`** judges a station by its unflagged values alone: a value flagged `suspect` is no coverage, so a station with only such values is skipped. For the checks that used to null (`range`, `elevation`, `consistency`, `floor`, and `stuck` of the DWD observation barometer and RMI) this is as before.

  For `stuck` of DWD road, which used to keep the value with the flag `1` and count it, it is a change: a road station with long stuck runs can be skipped where it was kept.

  So it is for the run rule of every other network and parameter (GH-3681), where a stuck run is left out of an interpolation and a summary, and a station that has only stuck readings in the window is skipped, as before it was not: in the DWD data read, about 1,500 of 93 million judged readings, apart from the barometer constants.

  So it is for `step`: a reading flagged `suspect:step` is left out of an interpolation and a summary (a spike of 100 hPa in the pressure of a station is no pressure to interpolate), and a window whose readings are all flagged skips the station, which the readings read (a few hundred in millions) do not make.

  So it is for `relations`, with a cost the others do not have: **both** readings of a broken pair are left out, so a good air temperature beside a wrong dew point is no air to interpolate either (in the DWD data read, 796 hourly, 1,850 10-minute and 5 daily readings, of 93 million judged).

  So it is for `source`: a station of `noaa/ghcn`, `metno/frost`, `chmi/observation`, `meteofrance/observation` or `dmi/observation` whose values the source flagged can be skipped where it was kept.

- **A rejected value carries only the hard verdict.** Where a hard check nulls a value and a soft one also finds it
  suspect, the value is null and the token is `rejected:<hard checks>,raw:<number>`; the soft check is not listed. A
  hard `floor` keeps the value, so a soft check that also finds it is listed before it.

- **`drop_nulls=True`** keeps dropping the rows of hard-rejected values, as it drops any null. A soft row has a value and
  stays. `drop_nulls=False`, or the wide shape, shows the rejected rows with their flags.

- **Unit conversion** acts on a soft value as on any other: the number is converted, and the flag stays. The `raw:` of a
  hard verdict is the text the source wrote, in the unit of the source (DMI's radiation is the megajoules it wrote).

- **The wide shape** has the flag beside each value, in `<parameter>_quality_flags`, with the same tokens.

- **Physical ranges in tests.** A value outside its range that carries `suspect:` is kept on purpose, so the range check
  of the provider tests accepts it.

</details>

## Setting the modes

One mode per check. A check that is not named keeps its mode, from the environment or its default.

```python
from wetterdienst import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["hourly/moisture/pressure_air_site"],
    start="2024-01-01",
    end="2024-01-31",
    options=Options(plausibility={"range": "soft", "stuck": "hard"}),  # a dict of options works as well
)
values = request.filter_by_station_id("01048").values().all()
```

A bare mode (`plausibility="soft"`) sets every check at once, and a check named beside it wins. A value other than `soft` or `hard` is refused.

<details>
<summary>The environment, the command line, REST and MCP</summary>

The same in the environment of a host, on the command line and as REST query parameters:

```bash
export WD_TS_PLAUSIBILITY__RANGE=soft
export WD_TS_PLAUSIBILITY__STUCK=hard

wetterdienst values --provider dwd --network observation --parameters hourly/moisture/pressure_air_site \
    --stations 01048 --timestamp 2024-01 --plausibility-range soft --plausibility-stuck hard

curl "http://localhost:7890/api/v1/values?provider=dwd&network=observation&parameters=hourly/moisture/pressure_air_site&stations=01048&timestamp=2024-01&plausibility_range=soft&plausibility_stuck=hard"
```

A bare mode sets every check at once: everything the source wrote, flagged and none of it nulled, is `soft`. A check
given beside it wins, so `soft` for all but the range is `soft` with `range` hard:

```python
from wetterdienst import Options

Options(plausibility="soft")  # all nine checks soft, the same as listing them
Options(
    plausibility={
        "range": "hard",
        "elevation": "soft",
        "stuck": "soft",
        "consistency": "soft",
        "floor": "soft",
        "limits": "soft",
        "source": "soft",
        "step": "soft",
        "relations": "soft",
    }
)
```

```bash
export WD_TS_PLAUSIBILITY=soft                  # every check soft ...
export WD_TS_PLAUSIBILITY__RANGE=hard           # ... but the range, which a check named beside it wins

wetterdienst values --provider dwd --network observation --parameters hourly/moisture/pressure_air_site \
    --stations 01048 --timestamp 2024-01 --plausibility soft --plausibility-range hard

curl "http://localhost:7890/api/v1/values?provider=dwd&network=observation&parameters=hourly/moisture/pressure_air_site&stations=01048&timestamp=2024-01&plausibility=soft&plausibility_range=hard"
```

In a Python mapping the checks are listed, so the shorthand there is the bare string; the environment, the command line
and REST have both the shorthand and the checks, and the checks win whatever the order. A value other than `soft` or
`hard` is refused.

The REST API takes `plausibility` and `plausibility_range`, `plausibility_elevation`, `plausibility_stuck`, `plausibility_consistency`, `plausibility_floor`, `plausibility_limits`, `plausibility_source`, `plausibility_step` and `plausibility_relations` on `values` and `statistics`; the `values` tool only `plausibility` and `plausibility_range`, the `statistics` tool only `plausibility` (a mode of another check is the server's, or that of `plausibility`); `/api/settings` reports the modes as set (a forecast network is soft in every check but `floor` and `limits` whatever they are).

A value other than `soft` or `hard` is refused.

</details>

## Bounds of your own (`limits`)

The option `value_limits` and the check `limits` belong together: the option gives the bounds, and the check judges by
them (`plausibility_limits` sets its mode, and `rejected:limits` or `suspect:limits` flags a value).

- **bounds**: `(low, high)`, both ends included; one of the two may be `None`.
- **names**: a parameter (`temperature_air_mean_2m`) in every dataset, or `resolution/dataset/parameter` in that one.
- **unit**: that of the values you ask for.
- **mode**: hard by default; `soft` keeps the value and flags it.
- **a wrong name** is an error.

```python
from wetterdienst import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=["daily/climate_summary/temperature_air_mean_2m", "daily/climate_summary/precipitation_amount"],
    start="2024-01-01",
    end="2024-01-31",
    options=Options(
        value_limits={"temperature_air_mean_2m": (-30, 45), "precipitation_amount": (None, 200)},
        plausibility={"limits": "soft"},  # keep what is outside, flagged `suspect:limits` (hard is the default)
    ),
)
values = request.filter_by_station_id("01048").values().all()
```

<details>
<summary>Other units and surfaces, and how a bound is read</summary>

- **bounds**: `(low, high)`, both ends included in what is plausible. Either may be `None` (`null`) for no bound at that end, but not both. `low` may not exceed `high`, and a bound is a finite number: NaN and infinity are refused
- **names**: a canonical parameter name (`temperature_air_mean_2m`), which holds in every dataset that serves it, or `resolution/dataset/parameter` (`daily/climate_summary/temperature_air_mean_2m`), which holds in that dataset only. The dataset is named as a request names it: `daily/kl/...`, the source's own names and any casing work. Where both name a parameter, the one with the dataset wins **as a whole**: its pair is used and the other pair is not combined with it
- **unit**: the unit of the values the request returns: `unit_targets` if you ask for one (`(-22, 113)` for degrees Fahrenheit), the default unit of the quantity otherwise (a humidity is a percent, `(0, 90)`), and the unit of the source with `convert_units` off. The core converts the bounds to the canonical unit and judges the reading there, as it does for [the table of ranges](plausibility/judging.md#the-table-of-ranges), before it is rounded for the answer
- **mode**: `plausibility={"limits": ...}`: **hard** by default (`rejected:limits,raw:<number>`, the value null), **soft** keeps the value and flags it `suspect:limits`. A bare `plausibility="soft"` covers it like every check
- **a name that is none**: an error, never ignored: a typo would be indistinguishable from having set no bound. A name that is a parameter but that your request does not read does nothing, so one set of bounds can serve requests for any network

The table of ranges is generous on purpose: it finds a value that is a defect of the source and never a record (the one exception is the 1 % floor of a relative humidity, [why](plausibility/judging.md#relative-humidity-under-one-percent)).

Where you know more (a station in a valley that never reads 45 °C, a rain gauge that cannot have caught 200 mm in an hour), you set the bounds yourself, per parameter, and the check `limits` judges every reading against them.

It is a separate check from `range`: the physical ranges are not changed, and a value outside both carries both verdicts, joined with `+` as with any two checks (`rejected:limits+range,raw:4021`) where both are hard or both soft. Where one is hard and nulls the value, it is the hard verdict alone (`range` hard and `limits` soft: `rejected:range,raw:4021`).

A bound in another unit, and one for a single dataset (bounds for `temperature_air_mean_2m` in the daily climate summary
alone, in degrees Fahrenheit):

```python
Options(unit_targets={"temperature": "degree_fahrenheit"}, value_limits={"daily/climate_summary/temperature_air_mean_2m": (-22, 113)})
```

The same on the other surfaces. A pair is `[low, high]` in JSON, with `null` for an end that is not set:

```bash
export WD_TS_VALUE_LIMITS='{"temperature_air_mean_2m": [-30, 45], "precipitation_amount": [null, 200]}'
export WD_TS_PLAUSIBILITY__LIMITS=soft

wetterdienst values --provider dwd --network observation --parameters daily/kl --stations 01048 --timestamp 2024-01 \
    --value-limits temperature_air_mean_2m=-30:45 --value-limits precipitation_amount=:200 --plausibility-limits soft

curl -G "http://localhost:7890/api/v1/values" --data-urlencode "provider=dwd" --data-urlencode "network=observation" \
    --data-urlencode "parameters=daily/kl" --data-urlencode "stations=01048" --data-urlencode "timestamp=2024-01" \
    --data-urlencode 'value_limits={"temperature_air_mean_2m": [-30, 45], "precipitation_amount": [null, 200]}' \
    --data-urlencode "plausibility_limits=soft"
```

`--value-limits` is repeated for more parameters and takes either `name=low:high` (an end left empty is no bound) or a JSON object.

The bounds that a command or a request gives are merged into the ones the environment sets, the entry of the request winning for a name both give (as the unit targets are); `WD_TS_VALUE_LIMITS__<NAME>='[low, high]'` sets one name from the environment, and a name with a dataset (it has slashes) can only be set in the JSON of `WD_TS_VALUE_LIMITS`.

The REST API takes `value_limits` (JSON) and `plausibility_limits` on `values` and `statistics`, and `/api/settings` reports both as set; the MCP tools take neither (a value that changes nothing is let go: the server's own, the mode the check has anyway, an empty `value_limits`; any other is refused, see [MCP](../usage/mcp/arguments.md#what-a-tool-does-not-take)).

`interpolate` and `summarize` take neither as a parameter, but read `WD_TS_VALUE_LIMITS` of the server like any option, and leave out a value that is `suspect:limits`.

**A forecast follows the mode.**

Unlike `range` and the other built-in checks but `floor`, `limits` is not made soft on a network whose `kind` is `forecast` (`dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`): the bounds are yours, so a forecast value outside them is null with `rejected:limits,raw:<number>` by default and kept, flagged `suspect:limits`, where you set `plausibility_limits` soft, as for an observation.

The `range` of the same value stays soft there and flags it `suspect:range`, and the token of a value both find is `rejected:limits,raw:<number>` (a rejected value carries the hard checks alone).

**A value is judged as it was read.** A reading that is exactly on a bound stays, in whatever unit the bound is written (the converted bound is given a margin of a part in a billion, the noise of a conversion). The bound is compared with the number before it is rounded for the answer, so a 45.00004 °C beside a bound of 45 is outside it although the answer, rounded to the decimals of its unit, may read 45.0.

A reading that carries a code of the source (`raw:-999`) is the source's meaning and is judged by nobody, as for every check. A bound that is no value of the unit it is in (a negative Beaufort number as a speed) is the request's error, a 400 for REST, before any station's values are read.

A key is kept in one spelling where that does not change what it names: `daily/kl/tmk` is `daily/climate_summary/temperature_air_mean_2m`, so that a bound a request gives replaces the host's for the same parameter however either is written; of two spellings of one key the later pair wins.

A key of one network's own names (`hourly/ogd-smn/rre150h0`) stays as it is, and where it and a wider key (`hourly/data/precipitation_amount`, which names that parameter in thirteen networks) both name a parameter, the one that names fewer wins, whatever the order they are given in. A name that is the old name of a renamed parameter is read as the new one, with a warning.

</details>

<details>
<summary>Where the other sections went</summary>

#### The tokens

[What you see in `quality_flags`](#what-you-see-in-quality_flags)

#### The limit of a run

[How each check judges: The limit of a run](plausibility/judging.md#the-limit-of-a-run)

#### What `stuck` does not judge

[How each check judges: What `stuck` does not judge](plausibility/judging.md#what-stuck-does-not-judge)

#### How it relates to the rules that were there

[How each check judges: How it relates to the rules that were there](plausibility/judging.md#how-it-relates-to-the-rules-that-were-there)

#### What it found in real data

[How each check judges: What it found in real data](plausibility/judging.md#what-it-found-in-real-data)

#### The limits of a jump (`step`)

[How each check judges: The limits of a jump (`step`)](plausibility/judging.md#the-limits-of-a-jump-step)

#### What `step` does not judge

[How each check judges: What `step` does not judge](plausibility/judging.md#what-step-does-not-judge)

#### How `step` relates to `elevation` and `range`

[How each check judges: How `step` relates to `elevation` and `range`](plausibility/judging.md#how-step-relates-to-elevation-and-range)

#### What `step` found in real data

[How each check judges: What `step` found in real data](plausibility/judging.md#what-step-found-in-real-data)

#### The relations of one row (`relations`)

[How each check judges: The relations of one row (`relations`)](plausibility/judging.md#the-relations-of-one-row-relations)

#### How `relations` differs from `consistency`

[How each check judges: How `relations` differs from `consistency`](plausibility/judging.md#how-relations-differs-from-consistency)

#### What `relations` does not judge

[How each check judges: What `relations` does not judge](plausibility/judging.md#what-relations-does-not-judge)

#### What `relations` found in real data

[How each check judges: What `relations` found in real data](plausibility/judging.md#what-relations-found-in-real-data)

#### How `relations` relates to `step`

[How each check judges: How `relations` relates to `step`](plausibility/judging.md#how-relations-relates-to-step)

#### The effect on `step`

[How each check judges: The effect on `step`](plausibility/judging.md#the-effect-on-step)

#### The table of ranges

[How each check judges: The table of ranges](plausibility/judging.md#the-table-of-ranges)

#### Relative humidity under one percent

[How each check judges: Relative humidity under one percent](plausibility/judging.md#relative-humidity-under-one-percent)

#### What a table for the world cannot catch

[How each check judges: What a table for the world cannot catch](plausibility/judging.md#what-a-table-for-the-world-cannot-catch)

#### The source's own verdict (`source`)

[How each check judges: The source's own verdict (`source`)](plausibility/judging.md#the-sources-own-verdict-source)

#### Where each check runs

[How each check judges: Where each check runs](plausibility/judging.md#where-each-check-runs)

#### How the core judges

[How each check judges: How the core judges](plausibility/judging.md#how-the-core-judges)

#### Caveats

[How each check judges: Caveats](plausibility/judging.md#caveats)

</details>

```{toctree}
:hidden:

How each check judges <plausibility/judging.md>
```
