# License

```{include} ../LICENSE.md
:start-line: 1
:relative-docs: docs/
```

## Third-party data in the package

The country borders of the station map (`wetterdienst/io/natural_earth_50m_countries.topojson`) are the countries of
Natural Earth 1:50m, in the TopoJSON of [world-atlas](https://github.com/topojson/world-atlas) 2.0.2: Natural Earth data
is public domain, "Made with Natural Earth. Free vector and raster map data at
[naturalearthdata.com](https://www.naturalearthdata.com)".

The other names of places for the search by station name (`wetterdienst/util/place_names.csv.gz`) are a selection of the
names of [GeoNames](https://www.geonames.org), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The written station names of MOSMIX, DMO and POI (`wetterdienst/provider/dwd/station_names.csv` and
`station_name_words.txt`) are made of data of Deutscher Wetterdienst and of [GeoNames](https://www.geonames.org), both
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The OPERA radar sites (`wetterdienst/provider/eumetnet/opera/sites.json.gz`) are from EUMETNET OPERA's database. EUMETNET
OPERA gave permission in November 2026 to use the list and pass it on, credit "EUMETNET OPERA"; the source page states no
licence and OPERA has not decided one. The positions of the DWD sites Flechtdorf and Eisberg are Deutscher
Wetterdienst's instead of OPERA's. [Data use](data/provider/data-use.md) says more.

## Pictures of the app

The pictures in `app/public/about/` (the About panels of the app) are not covered by the MIT licence above: they are files
of Wikimedia Commons under their own free licences (public domain, CC BY-SA), listed with their authors in
[`app/public/about/README.md`](https://github.com/earthobservations/wetterdienst/blob/main/app/public/about/README.md).
The repository's `NOTICE.md` says the same.

Cite us with

[![DOI](https://zenodo.org/badge/160953150.svg)](https://doi.org/10.5281/zenodo.3960624)