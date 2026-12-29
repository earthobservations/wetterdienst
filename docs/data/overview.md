# Overview

This chapter provides an informative overview of the data accessible via the `wetterdienst` service and the associated
usage conditions. `wetterdienst` facilitates user access to data from various agencies, including the German Weather
Service (DWD). The data is published by the agencies under licences that differ, and not all of them are open: some ask
for the source to be named, one is reported under a non-commercial licence without derivatives (IMGW). The page on
[licences and credit lines](provider/licenses.md) lists the licence and the credit line of every provider in one table,
and each provider's page links its terms.
Please take a moment to review them and to give the credit line the provider asks for. `wetterdienst` changes the
data it hands over (it is reshaped into one table and its units are converted), which every answer says in its
`metadata`; the page on licences says how.

Here's a quick overview of the data sources currently supported by `wetterdienst`:

- DWD (Deutscher Wetterdienst / German Weather Service / Germany)
    - Observation
        - Historical (last ~300 years), recent (500 days to yesterday), now (yesterday up to last hour)
        - Every minute to yearly resolution
        - Time series of stations in Germany
        - see the [rdwd](https://brry.github.io/rdwd/) pages for an interactive map and table of available datasets
    - Mosmix - statistical optimized scalar forecasts extracted from weather models
        - Point forecast
        - more than 5000 stations worldwide
        - Both MOSMIX-L and MOSMIX-S is supported
        - `small` (MOSMIX-S): 40 parameters, `large` (MOSMIX-L): 114
    - DMO - timeseries extracted from weather models
        - Point forecast
        - `icon`: more than 5000 stations worldwide, 23 parameters
        - `icon_eu`: the stations it is published for, about 3700, 19 parameters
    - Road
        - Historical weather observations of the road weather stations on German roads
    - SWSMOS
        - road weather forecast (Straßenwetter-MOS) for ~1800 German road weather stations
        - hourly, out to +167 hours; air/dew/road-surface temperature, precipitation, road condition
    - POI
        - current weather reports, the observed counterpart to MOSMIX
        - hourly, roughly the last day, for the MOSMIX stations that report
    - Pollen
        - forecast of the pollen load of eight pollen types for 27 regions of Germany
        - daily, today, tomorrow and the day after; no coordinates, the regions are found by name or id
    - UVI
        - forecast of the UV index for 38 places in Germany
        - daily, the highest UV index of today, tomorrow and the day after
    - Phenology
        - observed plant development dates from the phenological network, reaching back to 1925
        - annual resolution; 110 plant datasets across the annual and immediate reporter groups
    - Derived
        - heating and cooling degree days, the climate correction factor, radiation and sunshine duration, soil data
        - hourly, daily and monthly resolution, for stations in Germany
    - Radar
        - 17 locations in Germany
        - Composite (RV, WN, RS, HX, DMAX, VII, HymecNG), Radolan (RW, RY, SF, YW), Sites (including the unfiltered polarimetric sweeps), KONRAD3D, mesocyclones and Radolan_CDC
        - Radolan: calibrated radar precipitation
        - Composite RV (5-minute precipitation) and WN (reflectivity), each with a two-hour forecast
    - Alerts
        - the public weather warnings (CAP), all currently active ones, by community or district
        - a rolling window of about 48 hours of snapshots, no archive
    - Storm cells (`storm_cells`)
        - the thunderstorm cells KONRAD3D detects in the radar data: severity, hail, heavy rain and gust flags, speed, direction, outline and forecast track
        - the newest scan or one of the last 48 hours, every 5 minutes, no archive
    - KOSTRA heavy rainfall (`kostra`)
        - the heavy-rainfall statistics KOSTRA-DWD (2020, and the previous 2010R) for the grid cell of a point: depth, intensity and uncertainty of a rain by duration (5 minutes to 7 days) and return period (1 to 100 years)
        - a point lookup, no time axis; static files (2020: December 2022, 2010R: March 2020)
- AEMET (Agencia Estatal de Meteorología / State Meteorological Agency / Spain)
    - Observation
        - climatological data from the Spanish station network
        - hourly, daily, monthly and annual resolution
        - requires a free API key from opendata.aemet.es (`WD_AUTH__AEMET`)
- CHMI (Český hydrometeorologický ústav / Czech Hydrometeorological Institute / Czechia)
    - Observation
        - observations from the Czech station network
        - 10-minute, hourly, daily, monthly and annual resolution
        - open data, no authentication required
- DMI (Danmarks Meteorologiske Institut / Danish Meteorological Institute / Denmark)
    - Observation
        - quality-controlled climate data from stations in Denmark, Greenland and the Faroe Islands
        - hourly, daily, monthly and annual resolution
        - ~1060 stations; open data, no authentication required
- ECCC (Environnement et Changement Climatique Canada / Environment and Climate Change Canada / Canada)
    - Historical Weather Observations
        - Historical (last ~180 years)
        - Hourly, daily, monthly resolution
        - Time series of stations in Canada
- FMI (Ilmatieteen laitos / Finnish Meteorological Institute / Finland)
    - Observation
        - observations from the Finnish station network via the open WFS interface
        - hourly and daily resolution
        - open data, no authentication required
- Geosphere (Geosphere Austria, formerly Central Institution for Meteorology and Geodynamics)
    - Observation
        - historical meteorological data of Austrian stations
- HungaroMet (Hungarian Meteorological Service / Hungary)
    - Observation
        - 10-minute, hourly, daily and monthly observations of the automatic stations (342 in the list), the 10-minute wind of 24 wind stations and the daily precipitation of the rain gauges (1,001 in the list)
        - historical (2002 on), recent and current values; open data, no authentication required
- IMGW (Institute of Meteorology and Water Management)
    - Meteorology
        - meteorological data of polish weather stations
        - daily and monthly summaries
- IPMA (Instituto Português do Mar e da Atmosfera / Portuguese Institute for Sea and Atmosphere / Portugal)
    - Observation
        - near-real-time hourly observations from the Portuguese automatic station network
        - ~222 stations; recent only (rolling ~last day, no historical archive)
        - open data, no authentication required
- KNMI (Koninklijk Nederlands Meteorologisch Instituut / Royal Netherlands Meteorological Institute / Netherlands)
    - Observation
        - observations from the Dutch station network
        - 10-minute, hourly, daily, monthly and annual resolution
        - requires a free EDR API key from developer.dataplatform.knmi.nl (`WD_AUTH__KNMI_EDR`)
- LHMT (Lietuvos hidrometeorologijos tarnyba / Lithuanian Hydrometeorological Service / Lithuania)
    - Observation
        - hourly observations from the Lithuanian automatic station network via the api.meteo.lt REST API
        - ~52 stations; historical (back to ~2016)
        - open data, no authentication required
- NRCS (USDA Natural Resources Conservation Service / United States)
    - SNOTEL
        - snow depth, snow water equivalent, precipitation, air and soil temperature of the snow telemetry network
        - 919 stations in service (934 listed) in the western United States and Alaska; daily and hourly values
        - open data, no authentication required
- Météo-France (French National Meteorological Service / France)
    - Synop
        - SYNOP observations at the native 3-hourly reporting interval
        - ~190 stations across metropolitan France and overseas territories, 1996 to present
    - Observation
        - 6-minute, hourly, daily and monthly climatological summaries ("Données climatologiques de base")
        - a much larger network of several thousand stations, sharded by French department
- MeteoSwiss (Federal Office of Meteorology and Climatology / Switzerland)
    - Observation
        - historical, recent and now data of the SwissMetNet automatic weather station network
        - 10-minute, hourly, daily, monthly and annual resolution
        - ~158 stations
- MET Norway (Meteorologisk institutt / Norwegian Meteorological Institute / Norway)
    - Frost
        - Historical and recent observations from Norwegian station network
        - 10-minute, hourly, 6-hourly (historical only), daily, monthly and annual resolution
        - ~4,200 stations (closed ones included); requires free API key from frost.met.no
- Met Office (UK Met Office / United Kingdom)
    - Observation
        - historical UK land surface observations from the MIDAS Open archive on CEDA
        - daily and hourly resolution across eight datasets (daily rain, temperature and weather;
          hourly rain, weather, wind, radiation and soil temperature); some stations back to the
          19th century
        - annual releases, so the most recent ~6-12 months are not yet available
        - requires a free CEDA account (`WD_AUTH__CEDA=<username>:<password>`)
- NOAA (National Oceanic and Atmospheric Administration / United States of America)
    - Global Historical Climatology Network (GHCN)
        - hourly (GHCNh) and daily weather observations from around the globe
        - more than 100k stations
        - data for weather services which don't publish data themselves
- NWS (NOAA National Weather Service / United States of America)
    - Observation
        - recent observations (last week) of weather stations of the US, the Marshall Islands, Micronesia and Palau
        - note: the station list is currently sourced from a diverging source and may be incomplete
- RMI (Koninklijk Meteorologisch Instituut / Royal Meteorological Institute of Belgium / Belgium)
    - Observation
        - observations from the automatic weather station (AWS) network in Belgium
        - 10-minute, hourly and daily resolution
        - ~14 stations, back to 1995; open data, no authentication required
- SMHI (Sveriges meteorologiska och hydrologiska institut / Swedish Meteorological and Hydrological Institute / Sweden)
    - Observation
        - observations from the Swedish station network
        - 1-minute, hourly, daily and monthly resolution
        - open data, no authentication required

## River data

wetterdienst reads weather and climate data. It has no river gauges: the networks that had them (`wsv/pegel`,
`ea/hydrology`, `eaufrance/hubeau` and `imgw/hydrology`) were removed in 0.212.0. For river data use
[RivRetrieve](https://github.com/RivRetrieve/RivRetrieve), an open-source Python package (MIT, Python 3.13 or later)
that reads discharge, stage and water temperature from the agencies of many countries. It has no command line, REST API
or web app.

| Removed here | At RivRetrieve | Not there |
| --- | --- | --- |
| `wsv/pegel` (Germany, federal waterways) | `de_pegelonline` | groundwater, waves, conductivity, oxygen, turbidity, and the wind and air temperature at the gauges |
| `ea/hydrology` (England) | `uk_ea` | groundwater |
| `eaufrance/hubeau` (France) | `fr_hubeau` | |
| `imgw/hydrology` (Poland) | `pl_imgw` | |

A water temperature that a weather service measures is still here (`dwd/poi`, `knmi/observation`,
`hungaromet/observation`), and so is the weather data of `imgw/meteorology`.
