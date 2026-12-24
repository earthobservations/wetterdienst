# NOAA (National Oceanic and Atmospheric Administration)

## Overview

NOAA's Global Historical Climatology Network (GHCN) provides hourly (GHCNh) and daily
weather observations from more than 100,000 stations around the globe, making it a valuable
source for weather services that do not publish their data themselves. No authentication is
required.

## License

GHCN data is provided by NOAA's National Centers for Environmental Information (NCEI) as
open data under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) (see [GHCN](ghcn/index.md#license)). See the
[GHCN daily product page](https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily)
for citation and usage information. The pages read state no limit on requests for the files the library reads (the
`noaa-ghcn-pds` bucket of NOAA's Open Data Dissemination program, and NCEI's file server for the daily and the hourly data); neither
host's own terms of use were looked for.

## Update date

The `data_updated_at` of the [`metadata`](../../../usage/restapi/answers.md#when-the-data-was-updated) of an answer is when NCEI
(for `ghcn/daily`, when it is read from the AWS mirror, the bucket) last wrote the file of the station the values were read from (its `Last-Modified`).

```{toctree}
:hidden:

ghcn/index.md
```