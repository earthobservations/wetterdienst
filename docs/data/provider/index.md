# Providers

Every provider has a page here, with its networks, datasets and parameter tables and a link to its terms. Read these
two beside it:

- [Special values](../special_values.md): how every provider reads a calm, a trace, an obscured sky or a missing value.
  The parameter tables of each provider say what its source writes.
- [Licences and credit lines](licenses.md): the licence each provider publishes its data under and the credit line it
  asks for, in one table built from the provider metadata. Each provider's page links its terms and, in different
  detail, says what they ask of you.

The `unit` column of the parameter tables is the unit the provider publishes the parameter in (`unit_source` in the
answer of `coverage`, where it differs from `unit`). The values come back in the unit that `coverage` gives as `unit`
and `glossary` lists (Kelvin as degrees Celsius, eighths of the sky as a percentage), unless `convert_units` is off.

What the project does with the data, what the providers that need a key say about sharing it, and what the repository's
own files hold is on [what wetterdienst does with the data](data-use.md).

```{toctree}
:hidden:

licenses.md
data-use.md
aemet/index.md
chmi/index.md
dmi/index.md
dwd/index.md
eccc/index.md
fmi/index.md
geosphere/index.md
hungaromet/index.md
imgw/index.md
ipma/index.md
knmi/index.md
lhmt/index.md
meteofrance/index.md
meteoswiss/index.md
metno/index.md
metoffice/index.md
noaa/index.md
nrcs/index.md
nws/index.md
rmi/index.md
smhi/index.md
```