# Notice

The MIT licence in `LICENSE.md` covers the code and what the project wrote. It does not cover everything in this
repository:

- The pictures in `app/public/about/` are files of Wikimedia Commons under their own free licences (public domain,
  CC BY-SA), listed with their authors in `app/public/about/README.md`.
- The weather symbols in `app/public/yr-symbols/` have their own licence, in the `LICENSE` file there.
- The other names of places that the library ships (`src/wetterdienst/util/place_names.csv.gz`) are from GeoNames
  (https://www.geonames.org), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Only places with more
  than one name, or with one name that is spelled in two ways (`Zürich`, `Zuerich`), were taken, and only some of
  their names; `scripts/build_place_names.py` says which.
- The station names that the library ships (`src/wetterdienst/provider/dwd/station_names.csv` and
  `station_name_words.txt`) are taken from data of others:
  - names of observation stations from Deutscher Wetterdienst (https://opendata.dwd.de), CC BY 4.0;
  - accents of place names from GeoNames (https://www.geonames.org), licensed
    [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

  They were changed: matched to DWD's forecast stations, and their letters put into DWD's names.
  `scripts/build_station_names.py` says how.
- The OPERA radar sites that the library ships (`src/wetterdienst/provider/eumetnet/opera/sites.json.gz`) are from
  EUMETNET OPERA's database. EUMETNET OPERA gave permission in November 2026 to use the list and pass it on, credit
  "EUMETNET OPERA"; the source page states no licence and OPERA has not decided one. The numbers were converted from
  text, and the positions of Flechtdorf and Eisberg are Deutscher Wetterdienst's;
  `docs/data/provider/data-use.md` says more.
- The data of the providers, in the test fixtures and in the documentation, keeps its own terms; see
  `docs/data/provider/data-use.md`.
