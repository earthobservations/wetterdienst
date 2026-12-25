# Notice

The MIT licence in `LICENSE.md` covers the code and what the project wrote. It does not cover everything in this
repository:

- The pictures in `app/public/about/` are files of Wikimedia Commons under their own free licences (public domain,
  CC BY-SA), listed with their authors in `app/public/about/README.md`.
- The weather symbols in `app/public/yr-symbols/` have their own licence, in the `LICENSE` file there.
- The station names that the library ships (`src/wetterdienst/provider/dwd/station_names.csv` and
  `station_name_words.txt`) are taken from data of others:
  - names of observation stations from Deutscher Wetterdienst (https://opendata.dwd.de), CC BY 4.0;
  - accents of place names from GeoNames (https://www.geonames.org), licensed
    [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

  They were changed: matched to DWD's forecast stations, and their letters put into DWD's names.
  `scripts/build_station_names.py` says how.
- The data of the providers, in the test fixtures and in the documentation, keeps its own terms; see
  `docs/data/provider/data-use.md`.
