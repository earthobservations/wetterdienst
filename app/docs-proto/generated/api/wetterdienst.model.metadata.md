## wetterdienst.model.metadata

*module*

Metadata models for a provider.

### wetterdienst.model.metadata.CoverageNetwork

*class* (TypedDict)

A network in the list of every provider and its networks.

Whether the credentials are accepted is not in it: that takes a request to the provider, which a list of
every provider does not make, and `/api/auth` answers it for one network (GH-2564, GH-2641).

#### wetterdienst.model.metadata.CoverageNetwork.name_short

```python
name_short: str
```

#### wetterdienst.model.metadata.CoverageNetwork.country

```python
country: str
```

#### wetterdienst.model.metadata.CoverageNetwork.kind

```python
kind: NetworkKind
```

#### wetterdienst.model.metadata.CoverageNetwork.scope

```python
scope: ExtentScope
```

#### wetterdienst.model.metadata.CoverageNetwork.url

```python
url: str
```

#### wetterdienst.model.metadata.CoverageNetwork.auth

```python
auth: bool
```

#### wetterdienst.model.metadata.CoverageNetwork.configured

```python
configured: bool
```

#### wetterdienst.model.metadata.CoverageNetwork.date_required

```python
date_required: bool
```

### wetterdienst.model.metadata.ExtentDict

*class* (TypedDict)

`Extent` as `Wetterdienst.discover()` and `TimeseriesRequest.discover()` give it: a plain dict, as JSON has it.

`country_codes` is left out where there are none and for a national network, and a whole degree has no `.0`
(`Extent.model_dump(mode="json")`). The REST API describes the same member by `Extent`, in its own types.

#### wetterdienst.model.metadata.ExtentDict.scope

```python
scope: ExtentScope
```

#### wetterdienst.model.metadata.ExtentDict.continents

```python
continents: list[Continent]
```

#### wetterdienst.model.metadata.ExtentDict.country_codes

```python
country_codes: NotRequired[list[str]]
```

#### wetterdienst.model.metadata.ExtentDict.bbox

```python
bbox: list[float]
```

### wetterdienst.model.metadata.CoverageParameter

*class* (TypedDict)

A parameter of a dataset, with the unit its values come back in and, where it differs, the provider's.

`unit` is the unit of the values for a caller who passes no options: the target of the `unit_type`, the one
`glossary` gives (`degree_celsius` for a temperature, `percent` for a percentage), under the
environment's `unit_targets` and `convert_units`. A `unit_targets` a caller passes to `values` is not
followed: `coverage` takes no options. `unit_source` is the unit the provider publishes the parameter in
(`degree_kelvin`, `one_eighth`), which the values come in with `convert_units` off. Absent: the same as `unit`.

#### wetterdienst.model.metadata.CoverageParameter.name

```python
name: str
```

#### wetterdienst.model.metadata.CoverageParameter.name_original

```python
name_original: str
```

#### wetterdienst.model.metadata.CoverageParameter.unit_type

```python
unit_type: UnitType
```

#### wetterdienst.model.metadata.CoverageParameter.unit

```python
unit: str
```

#### wetterdienst.model.metadata.CoverageParameter.unit_source

```python
unit_source: NotRequired[Annotated[str, Field(description='The unit the provider publishes the parameter in, which the values come in with `convert_units` off. Absent: the same as `unit`.')]]
```

#### wetterdienst.model.metadata.CoverageParameter.description

```python
description: str | None
```

#### wetterdienst.model.metadata.CoverageParameter.aggregation

```python
aggregation: Annotated[Aggregation | None, Field(description="What the value is relative to its interval: the name's, else the provider's declaration where the source states it (`mean`, `max`, `sum`, ...; `instant` is a single reading). Null: not stated, which is not a reading.")]
```

#### wetterdienst.model.metadata.CoverageParameter.timestamp_position

```python
timestamp_position: Annotated[TimestampPosition | None, Field(description="Where the timestamp sits in the row's interval: `instant` (when the value was observed), `start`, `end` or `middle` of it. Null: not stated.")]
```

#### wetterdienst.model.metadata.CoverageParameter.lead_times

```python
lead_times: NotRequired[list[Literal['short', 'long']]]
```

### wetterdienst.model.metadata.CoverageDataset

*class* (TypedDict)

A dataset of a resolution.

#### wetterdienst.model.metadata.CoverageDataset.description

```python
description: str | None
```

#### wetterdienst.model.metadata.CoverageDataset.parameters

```python
parameters: list[CoverageParameter]
```

#### wetterdienst.model.metadata.CoverageDataset.extent

```python
extent: ExtentDict
```

### wetterdienst.model.metadata.CoverageResolution

*class* (TypedDict)

A resolution of a network.

#### wetterdienst.model.metadata.CoverageResolution.description

```python
description: str | None
```

#### wetterdienst.model.metadata.CoverageResolution.datasets

```python
datasets: dict[str, CoverageDataset]
```

### wetterdienst.model.metadata.unknown_name_message

```python
unknown_name_message(
    kind: str,
    item: str,
    where: str,
    models: Iterable[_NamedModel],
    budget: int = _NAMES_BUDGET,
    elsewhere: Iterable[ResolutionModel] = ()
) -> str
```

Build the message of a resolution or a dataset that a network does not have, as `discover()` raises it.

`elsewhere` are the resolutions of the network that were left out of the search, one of which may have the dataset.

### wetterdienst.model.metadata.is_quality_flag

```python
is_quality_flag(parameter: ParameterModel) -> bool
```

Say whether a parameter is a quality flag of the source, which the canonical table marks (`quality_flag`).

### wetterdienst.model.metadata.quality_flags_of

```python
quality_flags_of(
    dataset: DatasetModel,
    parameters: Iterable[ParameterModel] | None = None
) -> list[ParameterModel]
```

Give the quality flags of `dataset` that qualify the `parameters` read (all of the dataset's, if none are given).

A source that writes more than one quality column puts each before the parameters it qualifies (DWD's daily
`climate_summary`: `QN_3` FX FM, then `QN_4` and the rest), so a parameter belongs to the quality flag before it
in the dataset's declaration, which mirrors the order of the file. `DwdObservationValues._tidy_up_df` does the
same at parse time. A parameter that no flag precedes belongs to the first one, so that a dataset with a single
quality flag has it for every parameter whatever its place. The flags come back in the dataset's order, once each;
a dataset without a quality flag has none.

### wetterdienst.model.metadata.ParameterModel

*class* (BaseModel)

Parameter model for a provider.

A provider declares only what it itself knows: the canonical ``name`` as a foreign key into
``PARAMETERS``, the source's own ``name_original`` and the source's ``unit``. The ``unit_type``
is a property of the measured quantity rather than of the provider, so it is read from the
canonical table instead of being declared -- see ``unit_type`` below.

#### wetterdienst.model.metadata.ParameterModel.model_config

```python
model_config = ConfigDict(extra='forbid')
```

#### wetterdienst.model.metadata.ParameterModel.name

```python
name: str
```

#### wetterdienst.model.metadata.ParameterModel.name_original

```python
name_original: str
```

#### wetterdienst.model.metadata.ParameterModel.unit

```python
unit: str
```

#### wetterdienst.model.metadata.ParameterModel.description

```python
description: str | None = None
```

#### wetterdienst.model.metadata.ParameterModel.timestamp_position

```python
timestamp_position: TimestampPosition | None = None
```

#### wetterdienst.model.metadata.ParameterModel.aggregation

```python
aggregation: Aggregation | None = None
```

#### wetterdienst.model.metadata.ParameterModel.dataset

```python
dataset: SkipValidation[DatasetModel] = Field(default=None, exclude=True, repr=False)
```

#### wetterdienst.model.metadata.ParameterModel.unit_type

```python
unit_type: UnitType
```

The unit type of the measured quantity, from the canonical parameter table.

Resolved on access rather than at import, so an unknown name is caught by
``tests/test_api.py::test_metadata_parameter_table`` rather than by every user paying a
table lookup per declaration on every interpreter start.

A plain property rather than a ``computed_field``, so it does not reappear in
``model_dump()``. It is derived from ``name``, and re-emitting it per declaration would
put back at the serialization layer the duplication this model exists to remove. Callers
that want it from a dump can look the name up in ``PARAMETERS``; ``discover()`` and the
REST and CLI responses build their own dicts and report it as before.

#### wetterdienst.model.metadata.ParameterModel.effective_timestamp_position

```python
effective_timestamp_position: TimestampPosition | None
```

Where the stamp of this parameter sits in its interval: its own declaration, else its dataset's.

A dataset has a position only where its page row states it for every parameter, so a parameter under a dataset
value always has that position or its own override, and None means not stated. A dataset with a parameter the
row does not cover is mixed and declares None (`tests/test_docs.py`), so there is no way, and no need, to
say "not stated" under a value.

#### wetterdienst.model.metadata.ParameterModel.effective_aggregation

```python
effective_aggregation: Aggregation | None
```

What the value is relative to its interval: the canonical value of its name, else its own declaration.

A name the table decides (`_mean`, `_max`, `count_`, ...) always has the canonical value, since a declaration on
such a name is refused by the tests; a plain name has the provider's declaration where the source states a
statistic or a reading, and None where it states nothing ("not stated", not "a reading").

### wetterdienst.model.metadata.Extent

*class* (BaseModel)

Where the stations of a network are, which the country of its provider does not say.

#### wetterdienst.model.metadata.Extent.model_config

```python
model_config = ConfigDict(extra='forbid', frozen=True, title='Extent')
```

#### wetterdienst.model.metadata.Extent.scope

```python
scope: ExtentScope = Field(description=_SCOPE)
```

#### wetterdienst.model.metadata.Extent.continents

```python
continents: tuple[Continent, ...] = Field(min_length=1, description=_CONTINENTS)
```

#### wetterdienst.model.metadata.Extent.country_codes

```python
country_codes: tuple[str, ...] = Field(default=(), description=_COUNTRIES)
```

#### wetterdienst.model.metadata.Extent.bbox

```python
bbox: tuple[float, ...] = Field(min_length=4, max_length=4, description=_BBOX)
```

#### wetterdienst.model.metadata.Extent.same_as

```python
same_as(self, other: Extent) -> bool
```

Tell whether two extents say the same, whatever the order they name the continents and countries in.

### wetterdienst.model.metadata.DatasetModel

*class* (BaseModel)

Dataset model for a provider.

#### wetterdienst.model.metadata.DatasetModel.model_config

```python
model_config = ConfigDict(extra='forbid')
```

#### wetterdienst.model.metadata.DatasetModel.name

```python
name: str
```

#### wetterdienst.model.metadata.DatasetModel.name_original

```python
name_original: str
```

#### wetterdienst.model.metadata.DatasetModel.grouped

```python
grouped: bool
```

#### wetterdienst.model.metadata.DatasetModel.periods

```python
periods: list[Period]
```

#### wetterdienst.model.metadata.DatasetModel.description

```python
description: str | None = None
```

#### wetterdienst.model.metadata.DatasetModel.date_required

```python
date_required: bool
```

#### wetterdienst.model.metadata.DatasetModel.parameters

```python
parameters: list[ParameterModel]
```

#### wetterdienst.model.metadata.DatasetModel.timestamp_position

```python
timestamp_position: TimestampPosition | None = None
```

#### wetterdienst.model.metadata.DatasetModel.extent

```python
extent: Extent | SkipJsonSchema[None] = None
```

#### wetterdienst.model.metadata.DatasetModel.resolution

```python
resolution: SkipValidation[ResolutionModel] = Field(default=None, exclude=True, repr=False)
```

#### wetterdienst.model.metadata.DatasetModel.__init__

```python
__init__(self, data: Any = {}) -> None
```

Initialize the dataset model.

### wetterdienst.model.metadata.ResolutionModel

*class* (BaseModel)

Resolution model for a provider.

#### wetterdienst.model.metadata.ResolutionModel.model_config

```python
model_config = ConfigDict(extra='forbid')
```

#### wetterdienst.model.metadata.ResolutionModel.name

```python
name: str
```

#### wetterdienst.model.metadata.ResolutionModel.name_original

```python
name_original: str
```

#### wetterdienst.model.metadata.ResolutionModel.value

```python
value: Resolution = Field(alias='name', exclude=True, repr=False)
```

#### wetterdienst.model.metadata.ResolutionModel.periods

```python
periods: list[Period] | None = None
```

#### wetterdienst.model.metadata.ResolutionModel.description

```python
description: str | None = None
```

#### wetterdienst.model.metadata.ResolutionModel.date_required

```python
date_required: bool | None = None
```

#### wetterdienst.model.metadata.ResolutionModel.datasets

```python
datasets: list[DatasetModel]
```

#### wetterdienst.model.metadata.ResolutionModel.metadata_name

```python
metadata_name: str = Field(default='', exclude=True, repr=False)
```

#### wetterdienst.model.metadata.ResolutionModel.validate_datasets

```python
validate_datasets(cls, v: list[dict], validation_info: ValidationInfo) -> list[dict]
```

Validate datasets and set resolution for each dataset.

Reads the two cascading fields with ``get``: a field that failed its own validation is not
in ``validation_info.data`` at all, and indexing it would replace pydantic's report of what
was actually wrong -- an unknown period, say -- with a bare ``KeyError('periods')``.

A dataset that would have inherited such a field is then left out rather than validated:
it would otherwise be reported as missing a field it deliberately omits, once per dataset
-- 110 times over for one mistyped period in a `DwdPhenologyMetadata` resolution -- burying
the one error that is real. A dataset declaring the field itself is validated as usual, so
anything else wrong with it is still reported.

#### wetterdienst.model.metadata.ResolutionModel.__init__

```python
__init__(self, data: Any = {}) -> None
```

Initialize the resolution model.

### wetterdienst.model.metadata.LicenseModel

*class* (BaseModel)

The terms a provider publishes its data under, as the provider states them (GH-2561).

`spdx_id` is the identifier of the licence in the SPDX list, or an SPDX expression where the
provider names two that both apply (`CC-BY-4.0 AND NLOD-2.0`, MET Norway's); null where the terms
have no SPDX identifier, which is then told by `name` and `url` alone. `url` is a page of the
licence or of the provider's own terms, whichever states them.

#### wetterdienst.model.metadata.LicenseModel.model_config

```python
model_config = ConfigDict(extra='forbid', frozen=True)
```

#### wetterdienst.model.metadata.LicenseModel.spdx_id

```python
spdx_id: str | None
```

#### wetterdienst.model.metadata.LicenseModel.name

```python
name: str
```

#### wetterdienst.model.metadata.LicenseModel.url

```python
url: str
```

### wetterdienst.model.metadata.ProviderTerms

*class*

What a network without a metadata model says of its provider: the same fields a `MetadataModel` has for it.

The radar products and the warnings of `dwd` are standalone networks (`NetworkKind`), have no resolutions or
parameters to declare and so no `MetadataModel`, but an answer about them names who published the data and
under which terms all the same (GH-3059).

#### wetterdienst.model.metadata.ProviderTerms.name_local

```python
name_local: str
```

#### wetterdienst.model.metadata.ProviderTerms.name_english

```python
name_english: str
```

#### wetterdienst.model.metadata.ProviderTerms.country

```python
country: str
```

#### wetterdienst.model.metadata.ProviderTerms.country_code

```python
country_code: str | None
```

#### wetterdienst.model.metadata.ProviderTerms.copyright

```python
copyright: str
```

#### wetterdienst.model.metadata.ProviderTerms.license

```python
license: LicenseModel | None
```

#### wetterdienst.model.metadata.ProviderTerms.attribution

```python
attribution: str | None
```

#### wetterdienst.model.metadata.ProviderTerms.url

```python
url: str
```

#### wetterdienst.model.metadata.ProviderTerms.extent

```python
extent: Extent
```

#### wetterdienst.model.metadata.ProviderTerms.__init__

```python
__init__(
    self,
    name_local: str,
    name_english: str,
    country: str,
    country_code: str | None,
    copyright: str,
    license: LicenseModel | None,
    attribution: str | None,
    url: str,
    extent: Extent
) -> None
```

### wetterdienst.model.metadata.StationIdList

*class* (BaseModel)

The one station list of a network that the search for a WMO, WIGOS or ICAO id reads (GH-4075).

A network that publishes some of the three ids with its stations declares the list to look them up in: the
resolution and the dataset (every dataset of a network may list other stations, which the answer says by naming the
list it read) and the id columns that list fills. A network that declares none is not asked. The tests hold the
declaration to the list: the columns it names are the ones the station list of the network fills, so a network that
starts to publish an id, or stops, is told here and not found out by a search that misses it.

#### wetterdienst.model.metadata.StationIdList.model_config

```python
model_config = ConfigDict(extra='forbid', frozen=True)
```

#### wetterdienst.model.metadata.StationIdList.resolution

```python
resolution: str
```

#### wetterdienst.model.metadata.StationIdList.dataset

```python
dataset: str
```

#### wetterdienst.model.metadata.StationIdList.ids

```python
ids: tuple[StationIdColumn, ...]
```

### wetterdienst.model.metadata.MetadataModel

*class* (BaseModel)

Metadata model for a provider.

#### wetterdienst.model.metadata.MetadataModel.model_config

```python
model_config = ConfigDict(extra='forbid')
```

#### wetterdienst.model.metadata.MetadataModel.name

```python
name: str = Field(default='', exclude=True, repr=False)
```

#### wetterdienst.model.metadata.MetadataModel.name_short

```python
name_short: str
```

#### wetterdienst.model.metadata.MetadataModel.name_english

```python
name_english: str
```

#### wetterdienst.model.metadata.MetadataModel.name_local

```python
name_local: str
```

#### wetterdienst.model.metadata.MetadataModel.country

```python
country: str
```

#### wetterdienst.model.metadata.MetadataModel.country_code

```python
country_code: str | None
```

#### wetterdienst.model.metadata.MetadataModel.copyright

```python
copyright: str
```

#### wetterdienst.model.metadata.MetadataModel.license

```python
license: LicenseModel | None
```

#### wetterdienst.model.metadata.MetadataModel.attribution

```python
attribution: str | None
```

#### wetterdienst.model.metadata.MetadataModel.url

```python
url: str
```

#### wetterdienst.model.metadata.MetadataModel.kind

```python
kind: TimeseriesKind
```

#### wetterdienst.model.metadata.MetadataModel.extent

```python
extent: Extent
```

#### wetterdienst.model.metadata.MetadataModel.timezone

```python
timezone: TimeZoneName
```

#### wetterdienst.model.metadata.MetadataModel.auth

```python
auth: bool = False
```

#### wetterdienst.model.metadata.MetadataModel.station_id_list

```python
station_id_list: StationIdList | None = None
```

#### wetterdienst.model.metadata.MetadataModel.resolutions

```python
resolutions: list[ResolutionModel]
```

#### wetterdienst.model.metadata.MetadataModel.model_post_init

```python
model_post_init(self, _context: object) -> None
```

Tell each resolution which declaration it belongs to.

#### wetterdienst.model.metadata.MetadataModel.search_parameter

```python
search_parameter(
    self,
    parameter_search: ParameterSearch,
    budget: int = _NAMES_BUDGET,
    hints: int = _HINTS_SHOWN
) -> list[ParameterModel]
```

Search for a parameter in the metadata.

Raises a ``KeyError`` naming the part that did not match -- resolution, dataset or
parameter -- with the names closest to it, so a caller that drops the request
can say why it dropped it. `budget` is the number of characters the names may take (none for 0) and `hints` how
many whole strings the hint offers at most.

### wetterdienst.model.metadata.build_metadata_model

```python
build_metadata_model(metadata: dict, name: str) -> MetadataModel
```

Build a MetadataModel from a dictionary.

Attaches the descriptions kept in ``metadata.source_descriptions``, for parameters, datasets and
resolutions alike. Those are the curated descriptions the provider docs tables have always
carried. A description a provider module already declares wins, since that is a transcription of
the source's own wording and is only kept where it says at least as much as the curated text.
``DERIVED_DESCRIPTIONS`` fills only what no source supplies at all. A parameter none of these
describes reads the canonical sentence of its quantity from ``PARAMETERS``, so a provider whose
field means exactly what the quantity means keeps no copy of the sentence to drift from it.

``name`` becomes ``MetadataModel.name``. A declaration cannot set it itself: it is the one
top-level key ``extra="forbid"`` does not reject, and it is a plausible one to write next to
``name_short``, ``name_english`` and ``name_local``, where it would be silently overwritten.

### wetterdienst.model.metadata.check_on_unknown

```python
check_on_unknown(on_unknown: str) -> None
```

Refuse an ``on_unknown`` that is neither ``"raise"`` nor ``"warn"``, listing the two.

### wetterdienst.model.metadata.ParameterSearch

*class*

Dataclass to hold a search for a parameter.

#### wetterdienst.model.metadata.ParameterSearch.resolution

```python
resolution: str
```

#### wetterdienst.model.metadata.ParameterSearch.dataset

```python
dataset: str
```

#### wetterdienst.model.metadata.ParameterSearch.parameter

```python
parameter: str | None = None
```

#### wetterdienst.model.metadata.ParameterSearch.parse

```python
parse(cls, value: str | Iterable[str] | DatasetModel | ParameterModel) -> ParameterSearch
```

Parse a string or tuple or DatasetModel or ParameterModel into a ParameterSearch object.

#### wetterdienst.model.metadata.ParameterSearch.matches

```python
matches(self, parameter: ParameterModel) -> bool
```

Tell whether a parameter is the one this search names, by any of the names each part is addressed by.

The same names a request finds a parameter by (`search_parameter`): the canonical and the source's own, in any
casing, and the name of the `Resolution` member for a resolution. A search that names no parameter (a whole
dataset) matches none.

#### wetterdienst.model.metadata.ParameterSearch.concat

```python
concat(self) -> str
```

Concatenate resolution, dataset and parameter with '/'.

#### wetterdienst.model.metadata.ParameterSearch.__init__

```python
__init__(self, resolution: str, dataset: str, parameter: str | None = None) -> None
```

### wetterdienst.model.metadata.parse_parameters

```python
parse_parameters(
    parameters: _PARAMETER_TYPE,
    metadata: MetadataModel,
    on_unknown: Literal['raise', 'warn'] = 'raise'
) -> list[ParameterModel]
```

Parse one parameter or a sequence of them into the provider's parameter models.

A parameter the provider does not have, or one that is not shaped like a parameter at all, is
refused with an `InvalidParameterError` naming every such entry with its close match and the
names that would have matched, because returning less than was asked for without saying so is
the answer a caller cannot see. With ``on_unknown="warn"`` each is logged as a warning instead
and the others are still resolved and returned; only a request where nothing at all resolves
fails then, which the caller raises. A part that is not a string, nor an enumeration member
with a string value, is a ``TypeError`` and does propagate: it says the caller passed the wrong
kind of object rather than misspelled a name.

### wetterdienst.model.metadata.requested_by_kind

```python
requested_by_kind(
    parameters: _PARAMETER_TYPE,
    metadata: MetadataModel
) -> tuple[frozenset[tuple[str, str]], frozenset[tuple[str, str, str]]]
```

Tell which of what was asked for was a whole dataset and which a parameter by its name.

A request for ``hourly/large`` is read as every parameter of the dataset, which ``parse_parameters`` returns as
such: the flat list has lost that the caller named none of them. This keeps it, for what an answer says of a
parameter nobody named (``parameter-without-rows``). Returns the ``(resolution, dataset)`` of each entry that was a
dataset and the ``(resolution, dataset, name_original)`` of each that was a parameter, which one of a dataset also
asked for whole stays. An entry that does not resolve is left out: ``parse_parameters`` has said what is wrong with
it.

### wetterdienst.model.metadata.whole_datasets_kept

```python
whole_datasets_kept(
    parameters: _PARAMETER_TYPE,
    metadata: MetadataModel
) -> list[DatasetModel | ParameterModel]
```

Resolve what was asked for as `parse_parameters` does, but keep an entry that was a dataset as that dataset.

For a caller that hands the result to a request, which reads a ``DatasetModel`` as every parameter of the dataset
and so gives the same parameters, and knows from it that none of them was named (`requested_by_kind`).

### wetterdienst.model.metadata.group_parameters_by_dataset

```python
group_parameters_by_dataset(
    parameters: Iterable[ParameterModel]
) -> list[tuple[DatasetModel, list[ParameterModel]]]
```

Group parameters by the dataset they belong to, in order of first appearance.

Not ``itertools.groupby``, which only groups *consecutive* items: ``parse_parameters`` keeps
the order the caller asked in, so datasets interleaved across parameters -- say
``[daily/kl/temperature_air_mean_2m, daily/more_precip/..., daily/kl/precipitation_amount]`` --
produce one group per run rather than one per dataset. Downstream that means a dataset fetched
and parsed once per run instead of once, and, where the groups build a stations frame, one
duplicated station row per extra run.

Keyed on the resolution and dataset names rather than on the model, which defines ``__eq__``
without ``__hash__`` and is therefore unhashable.
