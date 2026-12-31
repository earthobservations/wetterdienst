# Data

What is served, by whom and under which terms. A reading is a number in a
[common unit](../usage/units.md), at a [timestamp](time_reference.md) that means what the provider says, possibly with a
[quality flag](quality-flags.md).

| You want to know | Page |
| --- | --- |
| who is served, and what | [providers at a glance](overview.md), and a [page for every provider](provider/index.md) |
| what each quantity is and its unit | [parameters](parameters.md) |
| why a reading is flagged or null | [quality flags](quality-flags.md) |
| what a calm, a trace, an obscured sky or a missing value is read to | [special values](special_values.md) |
| which numbers are kept and which nulled as impossible | [plausibility checks](plausibility.md) |
| what a timestamp means, for each provider | [time zones and reference times](time_reference.md) |

The licence of the data and the credit line to give are part of every answer of the REST API
(`metadata.provider`), together with a note that says wetterdienst processed the data. They are listed for every
provider on one page, [licences and credit lines](provider/licenses.md), and each provider's page links the terms:
check them before you publish anything built on the data.

```{toctree}
:hidden:

Providers at a glance <overview.md>
parameters.md
quality-flags.md
special_values.md
plausibility.md
time_reference.md
provider/index.md
```
