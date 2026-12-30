# Met Office

The Met Office provider reads MIDAS Open, the archive of the United Kingdom's land stations that CEDA hosts.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | United Kingdom |
| API key | needed, set as `WD_AUTH__CEDA` |
| Licence | [OGL-UK-3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| Credit line | Met Office (2019): Met Office MIDAS Open: UK Land Surface Stations Data (1853-current). Centre for Environmental Data Analysis. http://catalogue.ceda.ac.uk/uuid/dbd451271eb04662beade68da43546e1 |
| In a request | `provider="metoffice"` and a `network` |

<!-- /facts -->

## A first request

The daily maximum temperature of the first week of July 2024 at Heathrow (station `00708`), with your account in `WD_AUTH__CEDA`:

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.metoffice.observation import MetOfficeObservationRequest

request = MetOfficeObservationRequest(
    parameters=[
        "daily/temperature/temperature_air_max_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("00708").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=metoffice \
  --network=observation \
  --parameters=daily/temperature/temperature_air_max_2m \
  --stations=00708 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=metoffice" \
  -d "network=observation" \
  -d "parameters=daily/temperature/temperature_air_max_2m" \
  -d "stations=00708" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "metoffice",
  "network": "observation",
  "parameters": "daily/temperature/temperature_air_max_2m",
  "stations": "00708",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **Account:** a free CEDA account is needed.
- **No recent data:** the newest 6 to 12 months are not in the archive yet.
- **Terms:** CEDA's account terms apply besides the Open Government Licence ([terms](#license)).

## Networks

Stations' measurements are read as the network [observation](observation/index.md).

<details>
<summary>What the provider publishes</summary>

UK Met Office (MIDAS Open)

#### Overview

The Met Office provider serves UK land surface observations from the **MIDAS Open** archive
hosted at CEDA (the Centre for Environmental Data Analysis), covering daily and hourly
resolution. A free CEDA account is required.

</details>

## License

MIDAS Open is © Crown Copyright, Met Office and published under the
[UK Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/),
which permits copying, adaptation and commercial use with attribution. The
[MIDAS Open dataset catalogue record](https://catalogue.ceda.ac.uk/uuid/dbd451271eb04662beade68da43546e1/)
gives the citation under "Citable as", and its
[ISO record](https://catalogue.ceda.ac.uk/export/xml/gemini2.3/dbd451271eb04662beade68da43546e1.xml) says
"you must cite them correctly using the citation given on the CEDA Data Catalogue record". The
`attribution` of an answer is that citation, without the date of citation.

<details>
<summary>The terms in detail</summary>

The files are downloaded from the CEDA Archive with a token that the library mints from your CEDA account, so the
[CEDA Archive Terms and Conditions](https://help.ceda.ac.uk/article/4640-ceda-archive-terms-and-conditions) (version of
25 May 2018, read 2026-11-06) bind the account holder besides the licence. They ask the archive user: "Only to use the
service/resource for the purposes for which you were given access", "Not to use another person's account, nor to let
other people use your accounts, except by agreement with us", "To comply with any special conditions that may apply to
particular resources", and "To inform us if you believe your credentials have been compromised"; CEDA "may suspend your
access ... if it seems to us that you are breaking these Terms and Conditions". They state no rate limit. Whether a
server that answers other people's queries with your token is "letting other people use your account" they do not say:
the people it serves use the server, not the account, which is a reading and not CEDA's. The question was put to
CEDA on 2026-11-06 and it has not answered (2026-11-22); the hosted instance keeps serving MIDAS Open meanwhile. See [what it does with the data](../data-use.md#keys-and-credentials). Wetterdienst keeps a file for twelve hours.

</details>

```{toctree}
:hidden:

observation/index.md
```
