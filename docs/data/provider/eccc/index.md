# ECCC (Environment and Climate Change Canada)

Environment and Climate Change Canada (ECCC) publishes the historical observations of Canada's weather stations through its open API.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Canada |
| API key | not needed |
| Licence | [Environment and Climate Change Canada Data Services End-use Licence](https://eccc-msc.github.io/open-data/en/licence/) |
| Credit line | Data Source: Environment and Climate Change Canada. Contains information licenced under the Data Server End-use Licence of Environment and Climate Change Canada. |
| In a request | `provider="eccc"` and a `network` |

<!-- /facts -->

## A first request

The daily maximum temperature of the first week of July 2024 in Ottawa (station `4333`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.eccc.observation import EcccObservationRequest

request = EcccObservationRequest(
    parameters=[
        "daily/data/temperature_air_max_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("4333").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=eccc \
  --network=observation \
  --parameters=daily/data/temperature_air_max_2m \
  --stations=4333 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=eccc" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_max_2m" \
  -d "stations=4333" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "eccc",
  "network": "observation",
  "parameters": "daily/data/temperature_air_max_2m",
  "stations": "4333",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **No key** is needed.
- **Credit:** the licence asks for its own statement ([terms](#license)).

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

#### Overview

- Historical Weather Observations
    - Historical (last ~180 years)
    - Hourly, daily, monthly resolution
    - Time series of stations in Canada

</details>

## License

Wetterdienst reports the
[Environment and Climate Change Canada Data Services End-use Licence](https://eccc-msc.github.io/open-data/en/licence/)
(version 2.1.1, August 2026) as `license` for ECCC, with the credit line "Data Source: Environment and Climate Change
Canada. Contains information licenced under the Data Server End-use Licence of Environment and Climate Change Canada."
as `attribution`. The licence is titled "Data Services", and the statement it asks for says "Data Server": the credit
line quotes the statement as the licence words it.

<details>
<summary>The terms in detail</summary>

**How we know.** The OpenAPI document of the API the library reads, MSC GeoMet (`https://api.weather.gc.ca/openapi?f=json`,
read 2026-11-05), names that licence in its `info.license` and lists the collections `climate-stations`,
`climate-hourly`, `climate-daily` and `climate-monthly`, which are the ones the library reads. The collections state no
licence of their own.

**What the licence allows.** In our words, from the text read on 2026-12-28: a worldwide, royalty-free, perpetual,
non-exclusive licence to use the information, commercial use included, to copy, modify, publish, translate, adapt and
distribute it in any medium or format for any lawful purpose. Weather alerts must be reproduced without altering their
content or intent. The conditions are in section 3:

> Acknowledge the source of the Information by including any attribution statement specified by the Information
> Provider and/or Third Party Information Contributor and as indicated when you access the Information from
> Environment and Climate Change Canada (ECCC) data servers and, where possible, provide a link to this licence.
> Attribute data to the originator, including sources outside Environment and Climate Change Canada. For example;
> "Data Source: Environment and Climate Change Canada" or, in the case where data comes from multiple originators:
> "Data Source: Environment and Climate Change Canada and (''if possible indicate the Third Party Information
> Contributor'')" If the Information Provider or the Third Party Information Contributor does not provide a specific
> attribution statement, or if you are using Information from several information providers and multiple
> attributions are not practical for your product or application, you must use the following attribution statement:
> Contains information licenced under the Data Server End-use Licence of Environment and Climate Change Canada.

Two duties follow, and the credit line has a sentence for each. The licence's example, "Data Source: Environment and
Climate Change Canada", is for attributing the originator, which for the readings is ECCC. The collections specify no
attribution statement of their own, so the licence says to "use" the second text, which is the second sentence of the
credit line. The licence's URL goes with every answer (the `license.url` of the block, the `Link` header), for the
link to the licence the first paragraph asks for where possible. The licence grants no right to
personal information, to rights of third parties, to ECCC's names and logos, or to use the information in a way that
suggests ECCC endorses you (sections 4 and 5), and it comes with no warranty (section 6). Wetterdienst changes the data
it hands over (it is reshaped into one table, parameters are renamed and units converted, see
[licences and credit lines](../licenses.md#what-wetterdienst-does-to-the-data)), which the licence allows and which
every answer says in its `processing_note`. Section 9 says that the use of the information is governed by the licence in
force on the date you accessed it, so a newer version of the licence than the one read here applies to a later access.

**What the usage policy asks of a caller.** The [MSC Open Data Services Usage Policy](https://eccc-msc.github.io/open-data/en/usage-policy/)
"complements the End-use licence" (read 2026-12-28). For MSC GeoMet, which serves the API the library reads, it asks you to:

- "Clearly display the data source attribution as required by the End-use licence", and "Request and retrieve only data
  you intend to use".
- Contact ECCC if your use "involves 86,400 requests per day or higher (about 1 request per second)"; "Any consistent
  usage over this limit may be subject to having access limited or otherwise revoked".
- Pick the access mechanism that fits: "building a local archive of data should be performed using MSC Datamart
  services, not MSC GeoMet services".
- "Add a meaningful HTTP User-Agent header to HTTP requests", and use no `Cache-Control: no-cache` or
  `Pragma: no-cache` header.
- ECCC says "we reserve the right to block users who saturate our services". Its rules on bulk retrieval of
  WMS tiles and on directory listings of Datamart do not concern the collections read here.

What wetterdienst does: its requests carry the User-Agent `wetterdienst/<version> (<system>)` (see
[what wetterdienst does with the data](../data-use.md#how-it-asks-the-provider)), send no `no-cache` header, and keep
what they download for five minutes, which is a cache and no archive. Reading every station and year of the climate
collections through it is bulk retrieval of the kind the policy sends to Datamart, which the library does not read;
a use that builds an archive should contact ECCC first. The policy speaks of "you or your application" and does not say
whether a server that answers many callers (the hosted instance, any instance you run for others) is one user: our
reading is that it is.

**What points the other way.** The climate collections' canonical link goes to Climate Data Online
(`https://climate.weather.gc.ca`), and the
[Licence Agreement for Use of Environment and Climate Change Canada Data](https://climate.weather.gc.ca/prods_servs/attachment1_e.html)
of that site restricts redistribution:

> You are authorized to further distribute the data or software, including any portion
> of it, contained in this product under the following conditions only. No fee will be
> charged explicitly for this Environment and Climate Change Canada product to any party
> to whom it is distributed. (Charges for value-added services are permitted.). In
> consideration of the licence you are herein granted, you have the obligation to
> acknowledge the source of the Environment and Climate Change Canada Data with the
> following layout or something similar: based on Environment and Climate Change Canada
> data. Redistribution must occur so that any other party must agree to the same
> redistribution restrictions before use of the redistributed product is allowed.

Our reading is that this agreement belongs to Climate Data Online's bulk download product, which the library does not
read, and that the licence of the data server is the one that covers what it reads. That is our reading and not a
statement from ECCC. If your use depends on the difference, for instance because you pass the data on, ask ECCC.

</details>

```{toctree}
:hidden:

observation/index.md
```
