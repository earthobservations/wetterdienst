## wetterdienst.settings

*module*

Settings for the wetterdienst package.

### wetterdienst.settings.reveal

```python
reveal(secret: SecretStr | None) -> str | None
```

Return what a secret holds, or None where there is no secret.

The one place a credential is meant to be read back out, so that the sites that need the value
say plainly that they are taking it out of hiding.

### wetterdienst.settings.Auth

*class* (BaseModel)

Authentication credentials for providers requiring API keys.

Held as `SecretStr`, so that rendering the settings -- or a request, whose dataclass repr embeds
them -- does not print them. They are not logged anywhere in normal operation; what exposes them
is every ordinary way of looking at an object on a failure path: a pytest assertion diff, an
unhandled traceback, `print(request)`, a debugger, a notebook. Anyone pasting such a traceback
into an issue or a CI log would publish every credential they had configured (GH-1920).

`reveal()` takes a value back out, and is the only thing that should.

#### wetterdienst.settings.Auth.model_config

```python
model_config = ConfigDict(validate_assignment=True, hide_input_in_errors=True)
```

#### wetterdienst.settings.Auth.aemet

```python
aemet: SecretStr | None = Field(default=None)
```

#### wetterdienst.settings.Auth.knmi_edr

```python
knmi_edr: SecretStr | None = Field(default=None)
```

#### wetterdienst.settings.Auth.metno_frost

```python
metno_frost: tuple[SecretStr, SecretStr] | None = Field(default=None)
```

#### wetterdienst.settings.Auth.ceda

```python
ceda: tuple[SecretStr, SecretStr] | None = Field(default=None)
```

#### wetterdienst.settings.Auth.reject_a_masked_credential

```python
reject_a_masked_credential(cls, value: object) -> object
```

Refuse the mask that a dumped credential leaves behind.

Dumping the settings to JSON writes ten asterisks where a credential is -- that is the point
of holding them as secrets. Reading such a dump back would otherwise take the mask for the
credential and fail at the provider much later, with nothing at all to say why.

#### wetterdienst.settings.Auth.strip_a_key

```python
strip_a_key(cls, value: object) -> object
```

Keep a key without the whitespace around it, text of nothing but whitespace reading as unset.

The padding arrives from a `.env` value or a file saved with CRLF endings, and was sent to the
provider as part of the key, which refused it with nothing to say why (GH-2557). Only text is
stripped: any other value is passed on as it is, for the field to take or refuse.

#### wetterdienst.settings.Auth.validate_metno_frost

```python
validate_metno_frost(cls, value: object) -> object
```

Parse the Frost (client_id, secret) pair, a lone client id counting as one with no secret.

An all-digit client id arrives as an `int`, as the environment decodes a nested value as JSON
where it parses, and is still an id. Text starting with `[` is a pair, not a client id: it is
decoded as JSON, and refused where it does not decode (GH-2464). Other text is refused, before
any decoding, where it holds a character a client id cannot, such as `id:secret` (GH-2487). A
lone client id is the text stripped of the whitespace around it, and text of nothing but
whitespace, or an empty one, is no client id but unset (GH-2542). The same goes for the
elements of a pair: each is kept without its padding, and a pair whose client id is blank is
unset, as a lone one is, where it sent empty Basic auth (GH-2557). A mapping, or any other
value that is not iterable -- a float, `true`, a JSON object -- is left for the field to
refuse, which names it, where reading it as a pair failed with a bare `TypeError` or took
the object's keys (GH-2379).

#### wetterdienst.settings.Auth.validate_ceda

```python
validate_ceda(cls, value: object) -> object
```

Parse the CEDA (username, password) pair, e.g. from ``WD_AUTH__CEDA=username:password``.

A mapping, or a value that is neither that text nor iterable -- a number, `true` or a JSON
object, which the environment decodes as JSON -- is left for the field to refuse, which names
it, where reading it as a pair failed with a bare `TypeError` or took the object's keys
(GH-2379). Text starting with `[` is a pair, not `username:password`: it is decoded as JSON,
and refused where it does not decode (GH-2483). Each half is kept without the whitespace
around it, and text of nothing but whitespace, or a pair with a blank username, is unset
(GH-2557).

### wetterdienst.settings.default_cache_dir

```python
default_cache_dir(appname: str = 'wetterdienst') -> Path
```

Return the user's cache directory for `appname`, or a temporary one where there is no home.

platformdirs 4.12 raises `RuntimeError` where no home directory resolves (HOME unset and the
uid missing from the password database), and earlier versions returned the path with its `~`
unexpanded, which became a directory named `~` below the working directory. Either way
`Settings()` used to fail or misplace the cache, even with the cache disabled (GH-2408).

### wetterdienst.settings.Settings

*class* (BaseSettings)

Settings for the wetterdienst package.

#### wetterdienst.settings.Settings.model_config

```python
model_config
```

#### wetterdienst.settings.Settings.cache_disable

```python
cache_disable: bool = Field(default=False)
```

#### wetterdienst.settings.Settings.cache_dir

```python
cache_dir: Path = Field(default_factory=default_cache_dir)
```

#### wetterdienst.settings.Settings.fsspec_client_kwargs

```python
fsspec_client_kwargs: dict[str, Any] = Field(default_factory=_default_fsspec_client_kwargs)
```

#### wetterdienst.settings.Settings.auth

```python
auth: Auth = Field(default_factory=Auth)
```

#### wetterdienst.settings.Settings.use_certifi

```python
use_certifi: bool = Field(default=False)
```

#### wetterdienst.settings.Settings.fetch_ahead

```python
fetch_ahead: int = Field(default=FETCH_AHEAD, ge=0, le=FETCH_AHEAD_MAX)
```

#### wetterdienst.settings.Settings.restapi_max_stations

```python
restapi_max_stations: int = Field(default=RESTAPI_MAX_STATIONS, ge=0)
```

#### wetterdienst.settings.Settings.restapi_max_rows

```python
restapi_max_rows: int = Field(default=RESTAPI_MAX_ROWS, ge=0)
```

#### wetterdienst.settings.Settings.restapi_max_stream_rows

```python
restapi_max_stream_rows: int = Field(default=RESTAPI_MAX_STREAM_ROWS, ge=0)
```

#### wetterdienst.settings.Settings.restapi_max_groups

```python
restapi_max_groups: int = Field(default=RESTAPI_MAX_GROUPS, ge=0)
```

#### wetterdienst.settings.Settings.restapi_timeout

```python
restapi_timeout: float = Field(default=RESTAPI_TIMEOUT, ge=0, allow_inf_nan=False)
```

#### wetterdienst.settings.Settings.restapi_max_concurrent

```python
restapi_max_concurrent: int = Field(default=RESTAPI_MAX_CONCURRENT, ge=0)
```

#### wetterdienst.settings.Settings.restapi_allowed_hosts

```python
restapi_allowed_hosts: Annotated[tuple[str, ...], NoDecode] = Field(default=())
```

#### wetterdienst.settings.Settings.restapi_plotting

```python
restapi_plotting: bool = Field(default=False)
```

#### wetterdienst.settings.Settings.open_data_key_set

```python
open_data_key_set: bool
```

Tell whether a `knmi` key (`WD_AUTH__KNMI`) was given, that of the Open Data API, which is no longer read.

It is dropped, so that nothing is sent with it; `knmi/observation` says why it needs the EDR key instead.

#### wetterdienst.settings.Settings.settings_customise_sources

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

#### wetterdienst.settings.Settings.__init__

```python
__init__(
    self,
    cache_disable: bool = ...,
    cache_dir: str | Path = ...,
    fsspec_client_kwargs: Mapping[str, Any] = ...,
    auth: Auth | Mapping[str, Any] = ...,
    use_certifi: bool = ...,
    fetch_ahead: int = ...,
    restapi_max_stations: int = ...,
    restapi_max_rows: int = ...,
    restapi_max_stream_rows: int = ...,
    restapi_max_groups: int = ...,
    restapi_timeout: float = ...,
    restapi_max_concurrent: int = ...,
    restapi_allowed_hosts: str | list[str] | tuple[str, ...] = ...,
    restapi_plotting: bool = ...
) -> None
```

Build the settings from the fields, which the environment and `.env` fill where they are not given.

#### wetterdienst.settings.Settings.note_the_open_data_key

```python
note_the_open_data_key(cls, data: object) -> object
```

Drop a `knmi` key, the key of KNMI's Open Data API, and note that it was given (GH-3928).

`WD_AUTH__KNMI` held the key of the Open Data API, which `knmi/observation` read its NetCDF files with. KNMI is
read from its EDR API only now, which refuses that key, so the setting is gone. It is not refused here: a
process that still has it set (a `.env` file, a hosted instance) must go on serving every other provider. It is
warned about once (`model_post_init`), by name and never with its value, and `knmi/observation` refuses a
request that has no EDR key with the reason (`Settings.open_data_key_set`). A blank value is no key and is left
alone, as it always was.

#### wetterdienst.settings.Settings.refuse_removed_read_bufr

```python
refuse_removed_read_bufr(cls, data: object) -> object
```

Refuse ``read_bufr`` with the reason it is gone (GH-3287).

It parsed the BUFR products of the DWD radar sites onto ``RadarResult.df``, and DWD publishes no radar
product as BUFR any more, so the setting and the reader are removed. The ``WD_READ_BUFR`` variable is
ignored, as every variable no setting reads is; the BUFR of ``dwd/road`` is read without a setting.

#### wetterdienst.settings.Settings.refuse_removed_restapi_sql

```python
refuse_removed_restapi_sql(cls, data: object) -> object
```

Refuse ``restapi_sql`` with the reason it is gone.

It let the clients of the REST API and the MCP tools pass SQL to DuckDB on the server, which is no longer
offered there: the parameters are removed, so there is nothing for a setting to enable. Given in code it is
refused. The ``WD_RESTAPI_SQL`` variable is ignored, as every variable no setting reads is: a server that finds
it set to true says so once as it starts, and runs (`removed_settings`).

#### wetterdienst.settings.Settings.refuse_removed_ts_settings

```python
refuse_removed_ts_settings(cls, data: object) -> object
```

Refuse a ``ts_*`` setting with the way to set it now: the option of the request (GH-3128).

``Settings(ts_shape="wide")`` and ``settings={"ts_shape": "wide"}`` set what is an option of
the request since 0.148.0 (GH-2639), and were taken with a warning until GH-3128 removed them. They are refused
by name here, instead of as the settings that do not exist, so that the error says where to go.
The environment's ``WD_TS_*`` variables are `Options`' to read and never reach this.

#### wetterdienst.settings.Settings.merge_fsspec_client_kwargs

```python
merge_fsspec_client_kwargs(cls, value: object) -> object
```

Merge the caller's client kwargs into the defaults rather than replace them (GH-2269).

A dict of one's own -- the ``{"trust_env": True}`` the docs give for a proxy -- used to
replace the defaults whole, and with them the timeout and the User-Agent: requests then fell
back to aiohttp's own five minutes for the whole request, and went out with aiohttp's
User-Agent rather than wetterdienst's. Anything but a mapping is left for the field to
refuse.

#### wetterdienst.settings.Settings.read_allowed_hosts

```python
read_allowed_hosts(cls, value: object) -> object
```

Read the allowed hosts from a comma-separated string or a list, each normalised or refused (GH-3087).

The environment gives the text `localhost,127.0.0.1`; a list is what a caller of the constructor writes.
A blank item (a trailing comma) selects nothing.

#### wetterdienst.settings.Settings.model_post_init

```python
model_post_init(self, _context: object) -> None
```

Log what the settings were built with, once, as they are built.

Not a model validator: those run again for every assignment (`validate_assignment`) and for
`Settings.model_validate(settings)`, and logged these lines each time. So a field assigned
afterwards logs nothing; the lines say how the settings began.

### wetterdienst.settings.removed_settings

```python
removed_settings(env_file: str | Path = '.env') -> list[str]
```

Tell which variables are set to a true value that name a setting that was removed, to warn about them.

``WD_RESTAPI_SQL`` let the REST API and the MCP tools take SQL; they take none now. Set to a true value it asks
for a feature that is gone: the server says so once as it starts, naming the variable and never its value, and
runs without it, as it does with the key of KNMI's Open Data API (`Settings.note_the_open_data_key`), so that a
deployment that still sets it is not taken down by an upgrade. Set to a false value, to nothing or to what is
no boolean it asks for nothing, and is left alone. Read from the environment and from `.env`, as the settings
are.

### wetterdienst.settings.check_settings

```python
check_settings() -> list[str]
```

Build the settings and the options from the environment and `.env` alone, and tell what is wrong with them.

An empty list means they are valid.
