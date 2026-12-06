## wetterdienst.options

*module*

Options of a request: how the values come back, and how far a station may be to be interpolated from.

`Settings` is the host's configuration -- cache, network client, credentials -- and is read by the
providers. What is here is the request's: no provider reads it, only the values, the interpolation
and the summary do. The defaults come from the ``WD_TS_*`` variables, which `Settings` read as its
``ts_*`` settings until GH-2639, so an operator who set ``WD_TS_SHAPE`` changes nothing.

### wetterdienst.options.Options

*class* (BaseSettings)

How the values of a request come back and how its stations are chosen.

``plausibility`` names the mode of each check that judges a value (``Options(plausibility={"range": "soft"})``,
``WD_TS_PLAUSIBILITY__RANGE=soft``): a ``hard`` check nulls the value (``floor``: sets it to 0.0) and keeps
the number as ``rejected:<check>,raw:<number>`` in ``quality_flags``, a ``soft`` one keeps the value and flags it
``suspect:<check>`` (GH-3676). A check that is not named keeps its mode, from the environment or its default.
``limits`` sets bounds of your own per parameter (``Options(limits={"temperature_air_mean_2m": (-30, 45)})``,
``WD_TS_LIMITS``), in the unit the request returns, which the check ``limits`` judges (GH-3687).

The defaults are read from ``WD_TS_*`` (``WD_TS_SHAPE`` for `shape`), from the environment and
from a ``.env``, so that an operator sets them once for the host. An instance is frozen:
`replace` makes a changed copy, validated as a new one. The mappings it holds are not copied,
so change them through `replace` and not in place.

#### wetterdienst.options.Options.model_config

```python
model_config
```

#### wetterdienst.options.Options.humanize

```python
humanize: bool = True
```

#### wetterdienst.options.Options.shape

```python
shape: Literal['wide', 'long'] = 'long'
```

#### wetterdienst.options.Options.convert_units

```python
convert_units: bool = True
```

#### wetterdienst.options.Options.unit_targets

```python
unit_targets: dict[str, str] = Field(default_factory=dict)
```

#### wetterdienst.options.Options.skip_empty

```python
skip_empty: bool = False
```

#### wetterdienst.options.Options.skip_threshold

```python
skip_threshold: SkipThreshold = 0.95
```

#### wetterdienst.options.Options.skip_criteria

```python
skip_criteria: Literal['min', 'mean', 'max'] = 'min'
```

#### wetterdienst.options.Options.drop_nulls

```python
drop_nulls: bool = True
```

#### wetterdienst.options.Options.station_window_end_buffer

```python
station_window_end_buffer: StationWindowEndBuffer | None = None
```

#### wetterdienst.options.Options.geo_station_distance_homogeneous

```python
geo_station_distance_homogeneous: Annotated[float, Field(ge=0)] = _STATION_DISTANCE_HOMOGENEOUS
```

#### wetterdienst.options.Options.geo_station_distance_heterogeneous

```python
geo_station_distance_heterogeneous: Annotated[float, Field(ge=0)] = _STATION_DISTANCE_HETEROGENEOUS
```

#### wetterdienst.options.Options.geo_station_distance

```python
geo_station_distance: defaultdict[str, float] = Field(default_factory=dict)
```

#### wetterdienst.options.Options.geo_station_distance_resolution_factors

```python
geo_station_distance_resolution_factors: dict[str, float] = Field(default_factory=dict)
```

#### wetterdienst.options.Options.geo_use_nearby_station_distance

```python
geo_use_nearby_station_distance: Annotated[float, Field(ge=0)] | None = 1.0
```

#### wetterdienst.options.Options.geo_min_gain_of_value_pairs

```python
geo_min_gain_of_value_pairs: Annotated[float, Field(ge=0)] = 0.1
```

#### wetterdienst.options.Options.geo_num_additional_stations

```python
geo_num_additional_stations: Annotated[int, Field(ge=0)] = 3
```

#### wetterdienst.options.Options.plausibility

```python
plausibility: Plausibility
```

#### wetterdienst.options.Options.limits

```python
limits: dict[str, Limit] = Field(default_factory=dict, description=LIMITS_DESCRIPTION)
```

#### wetterdienst.options.Options.settings_customise_sources

```python
settings_customise_sources(
    cls,
    settings_cls: type[BaseSettings],
    init_settings: PydanticBaseSettingsSource,
    env_settings: PydanticBaseSettingsSource,
    dotenv_settings: PydanticBaseSettingsSource,
    file_secret_settings: PydanticBaseSettingsSource
) -> tuple[PydanticBaseSettingsSource, ...]
```

Take the sources as they are, but have the environment and `.env` refuse a value nested too deeply.

A copy made by `replace` takes the fields it is given alone: the environment would otherwise
be merged into a mapping handed over, and an override it set could not be taken away.

#### wetterdienst.options.Options.validate_limits_names

```python
validate_limits_names(cls, values: object) -> object
```

Check the names the limits are set for: a canonical parameter, or `resolution/dataset/parameter`.

#### wetterdienst.options.Options.validate_limits_spelling

```python
validate_limits_spelling(cls, values: dict[str, Limit]) -> dict[str, Limit]
```

Spell the names one way, so that a request's bound replaces the host's for the same parameter.

#### wetterdienst.options.Options.validate_unit_targets_before

```python
validate_unit_targets_before(cls, values: dict[str, str] | None) -> dict[str, str]
```

Take no unit targets for none.

#### wetterdienst.options.Options.validate_unit_targets_after

```python
validate_unit_targets_after(cls, values: dict[str, str]) -> dict[str, str]
```

Validate the unit targets, the units as well as the quantities.

#### wetterdienst.options.Options.validate_geo_station_distance_keys

```python
validate_geo_station_distance_keys(cls, values: object) -> object
```

Check the overridden parameter names.

#### wetterdienst.options.Options.validate_geo_station_distance_values

```python
validate_geo_station_distance_values(cls, values: dict[str, float]) -> dict[str, float]
```

Reject negative radii.

#### wetterdienst.options.Options.validate_geo_station_distance_resolution_factors_keys

```python
validate_geo_station_distance_resolution_factors_keys(cls, values: object) -> object
```

Check the resolutions.

#### wetterdienst.options.Options.validate_geo_station_distance_resolution_factors_values

```python
validate_geo_station_distance_resolution_factors_values(
    cls,
    values: dict[str, float]
) -> dict[str, float]
```

Reject negative factors.

#### wetterdienst.options.Options.expand_geo_station_distance

```python
expand_geo_station_distance(self) -> Self
```

Layer the per-parameter overrides onto the two radii and the parameter table.

Built here rather than in the field's default so that the two radii, which are fields of
their own and may themselves be overridden, are already known.

Runs more than once on the same instance, as `Options.model_validate(options)` runs it
again, so the overrides are captured only the first time: expanding the expansion would
take the whole table for overrides the user never wrote, which would then outrank a radius
given afterwards.

The mapping is written past validation, as the instance is frozen.

#### wetterdienst.options.Options.serialize_geo_station_distance

```python
serialize_geo_station_distance(self, _value: dict[str, float]) -> dict[str, float]
```

Dump the overrides that were given, not the mapping they were expanded into.

Dumping the expanded mapping would make the options unable to round-trip: every
heterogeneous parameter would come back as an explicit override and win over a
`geo_station_distance_heterogeneous` set alongside it, which is the very "set a number,
nothing happens" failure the validation here is about.

#### wetterdienst.options.Options.geo_station_distance_resolution_factor

```python
geo_station_distance_resolution_factor(self, resolution: str) -> float
```

Return the factor the heterogeneous radius is stretched by at this resolution.

#### wetterdienst.options.Options.geo_station_distance_for

```python
geo_station_distance_for(self, parameter_name: str, resolution: str) -> float
```

Return how far a station may be to still be used for this parameter at this resolution.

`geo_station_distance` answers the same question without the resolution, which is the
radius before it is scaled -- the radius at hourly resolution. A radius the user set for the
parameter by hand is returned as it was given: a number written out means that number, at
every resolution.

#### wetterdienst.options.Options.tidy

```python
tidy: bool
```

Return whether the time series is in tidy format.

#### wetterdienst.options.Options.drop_nulls_effective

```python
drop_nulls_effective: bool
```

Return whether rows without a value are dropped, which they are in the long shape alone.

`drop_nulls` keeps what the caller gave, and the wide shape does not turn it off, so an
option once wide dropped no nulls once it is long again (GH-2388). This is the value in
effect.

#### wetterdienst.options.Options.replace

```python
replace(self, changes: Any = {}) -> Options
```

Return a copy with `changes` made, validated as a new instance is.

The copy is built from this one's fields alone, so neither the environment nor a `.env` is
read again, and it logs nothing that a first instance has already said.

#### wetterdienst.options.Options.model_post_init

```python
model_post_init(self, _context: object) -> None
```

Log what the options were built with, once, as they are built.

Not a model validator: those run again for `Options.model_validate(options)`, and logged
this line each time.

### wetterdienst.options.options_from_mapping

```python
options_from_mapping(given: Mapping[str, Any], base: Options | None = None) -> Options
```

Build options from the ones a caller names, the rest as ``Options()`` has them.

The environment sets what is not named, as it does for ``Options()``; what is named replaces its
default wholesale. ``Options(**given)`` would merge the environment into a mapping that was
named -- a ``WD_TS_UNIT_TARGETS`` the caller never meant to keep would add to theirs -- so the
named options are laid over a base the environment has already shaped, as `Options.replace` does.
A shape that drops no nulls and a radius for a parameter never interpolated are noted, as they
are for options built the usual way. `base` is the ``Options()`` of the environment, for a
caller that has built it already.

### wetterdienst.options.resolve_options

```python
resolve_options(options: Options | Mapping[str, Any] | None) -> Options
```

Settle the options of a request from what it was given.

None gives the options of the environment and ``.env``. A mapping gives `options_from_mapping`,
and an `Options` is used as it is.
