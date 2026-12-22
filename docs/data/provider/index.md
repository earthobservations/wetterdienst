# Providers

How every provider reads a calm, a trace, an obscured sky or a missing value is on
[special values](../special_values.md); the parameter tables of each provider say what its source writes.
The `unit` column of those tables is the unit the provider publishes the parameter in, `unit_source` in the
answer of `coverage` where it differs from `unit`; the values come back in the unit `coverage` gives as `unit` and
`glossary` lists (Kelvin as degrees Celsius, eighths of the sky as a percentage), unless `convert_units` is off.

The licence each provider publishes its data under and the credit line it asks for are in one table on
[licences and credit lines](licenses.md), built from the provider metadata. Each provider's page below links its terms
and, in different detail, says what they ask of you. What the project does with the data, what the providers that need a
key say about sharing it, and what the repository's own files hold is on [what wetterdienst does with the data](data-use.md).

```{toctree}
:hidden:

licenses.md
data-use.md
aemet/index.md
chmi/index.md
dmi/index.md
dwd/index.md
ea/index.md
eaufrance/index.md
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
wsv/index.md
```