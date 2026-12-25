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
- The data of the providers, in the test fixtures and in the documentation, keeps its own terms; see
  `docs/data/provider/data-use.md`.
