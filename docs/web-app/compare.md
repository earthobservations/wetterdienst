# Compare

Put up to four stations or places side by side and see how their climates differ: temperature, rain, sunshine, frost days and summer days, over the years that they share. For Germany the values are the monthly values of the German Weather Service (DWD). For the rest of the world they are made from the daily values of NOAA's GHCN.

<p><a class="docs-open-tool" href="/compare?side=dwd/observation/01975&amp;side=dwd/observation/03379&amp;side=dwd/observation/05792">Open the comparison</a></p>

Before anything is chosen, the page offers a few examples: press one to see its result. A browser with saved places is
not shown them.

<figure class="docs-figure">
<picture class="docs-shot docs-shot-light">
<source media="(max-width: 640px)" srcset="/shots/compare/result-narrow-light.webp" width="780" height="1408">
<img src="/shots/compare/result-wide-light.webp" alt="Hamburg, Munich and the Zugspitze compared: the table of the climate summary with the differences from Hamburg" width="1100" height="728" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<source media="(max-width: 640px)" srcset="/shots/compare/result-narrow-dark.webp" width="780" height="1408">
<img src="/shots/compare/result-wide-dark.webp" alt="Hamburg, Munich and the Zugspitze compared: the table of the climate summary with the differences from Hamburg" width="1100" height="728" loading="lazy" :zoom="false">
</picture>
<figcaption>Hamburg-Fuhlsbüttel, München-Stadt and the Zugspitze over 1991 to 2020. Data: Deutscher Wetterdienst.</figcaption>
</figure>

## What you can do

Three steps take you from an empty page to a comparison you can pass on.

### 1. Choose the source and the sides

The switch at the top chooses **Germany (DWD)**, which the page starts with, or **Worldwide (NOAA)**. One comparison uses one source, so switching empties the sides.

Under **Side A** and **Side B**, search by the name or number of a station, or by the name of a town. **Add a station or place** brings a third and a fourth side.

**Tip:** you can also start where you are. The [Explorer](explorer.md) opens two to four chosen stations here (**Open in Compare**): DWD stations of the climate summary, or stations of NOAA GHCN's daily data. The [Map](map.md) leads here from a DWD or a NOAA GHCN station, and the temperature [stripes](climate-stripes.md) of a DWD station do too (**Compare with another station**).

<picture class="docs-shot docs-shot-light">
<img src="/shots/compare/sides-light.webp" alt="Three stations chosen as sides A, B and C, and the button that adds another" width="382" height="184" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/compare/sides-dark.webp" alt="Three stations chosen as sides A, B and C, and the button that adds another" width="382" height="184" loading="lazy" :zoom="false">
</picture>

### 2. Choose the years

The comparison starts with 1991 to 2020, the climate normal. Change **First year** and **Last year** for other years, 20 to 140 of them. The running year is not complete and does not count, so end with a year that is over.

<picture class="docs-shot docs-shot-light">
<img src="/shots/compare/years-light.webp" alt="The fields for the first and the last year" width="382" height="156" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/compare/years-dark.webp" alt="The fields for the first and the last year" width="382" height="156" loading="lazy" :zoom="false">
</picture>

### 3. Read the differences

One side is the reference. Every other side shows its value and how far it is from the reference. **Differences from** picks another one.

**Tip:** the line above the table says how many years count and how high the stations stand (with two sides, how much higher one stands than the other; with three or four sides worldwide, the heights are under **Details**). Open **Details** for the rest.

<picture class="docs-shot docs-shot-light">
<img src="/shots/compare/table-light.webp" alt="The choice of the reference and the table of the first four measures on a phone, each station with its value and difference" width="374" height="684" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/compare/table-dark.webp" alt="The choice of the reference and the table of the first four measures on a phone, each station with its value and difference" width="374" height="684" loading="lazy" :zoom="false">
</picture>

Below the table stand the twelve months of each measure: as charts with **Summary**, as numbers with **Table**. The switch is above the table.

<picture class="docs-shot docs-shot-light">
<img src="/shots/compare/chart-light.webp" alt="The mean air temperature of each month, one line for each of the three stations" width="374" height="265" loading="lazy" :zoom="false">
</picture>
<picture class="docs-shot docs-shot-dark">
<img src="/shots/compare/chart-dark.webp" alt="The mean air temperature of each month, one line for each of the three stations" width="374" height="265" loading="lazy" :zoom="false">
</picture>

**Download as CSV** takes the figures with you, and **Share** hands on the link to what you see.

## Example

Hamburg, Munich and the Zugspitze, the highest station in Germany, over 1991 to 2020. The differences from Hamburg:

| Measure, per year | Hamburg | Munich | Zugspitze |
| --- | --- | --- | --- |
| Air temperature | 9.7 °C | +0.4 K | −13.6 K |
| Precipitation | 771 mm | +169 mm | +1,305 mm |
| Frost days | 65 | +8 | +225 |
| Summer days | 30 | +24 | −30 |

The differences are calculated before rounding, so one can look off by one: Hamburg has 30 summer days and Munich 53, and the difference reads +24.

Munich is only a little warmer than Hamburg over the year, but has many more summer days. The Zugspitze, at 2,956 m, has no summer day at all.

## What is compared

| Measure | A year's figure is |
| --- | --- |
| Air temperature, daily maximum, daily minimum | the mean of its twelve months |
| Precipitation, sunshine duration, frost days, summer days | the total of its twelve months |

The figure of a station is the mean of these yearly figures. A frost day has a minimum below 0 °C, a summer day a maximum of at least 25 °C. Temperature differences are given in kelvin (K), where 1 K is a step of 1 °C. The values come in °C, mm and hours, whatever the Settings page says.

## Stations worldwide

With **Worldwide (NOAA)**, pick any station of NOAA's GHCN daily, or a town. A town, or your position, stands for the closest station within 50 km that still reports and whose record is long enough for the years you ask for. The closest such station with a number of the World Meteorological Organization, which marks a weather station, is taken instead if its height differs from that of the closest station of all by at most 150 m, or by no more than the other one's; where no record is long enough, the closest station is used. The first load of a station can take up to 20 seconds.

The daily values have gaps, so the rules differ from DWD's. They follow WMO-No. 1203, section 4.4:

- A month of a mean temperature, frost days or summer days counts if at most 10 days are missing, and no more than 4 in a row. A count of days is scaled from the days observed to the whole month.
- A month of precipitation needs every day.
- A value NOAA has flagged as suspect counts as missing.
- The figure of a month is its mean over the years in which all stations have it, at least 80 % of the years you ask for (24 of 30). The figure of a year is made from the twelve monthly figures.

**Years behind each figure** shows, for every month, how many years each station has and how many they have in common. A row without a figure says why.

There is no sunshine, and no mean temperature is estimated where a station reports none. NOAA's list does not say which station measures what, so a station may turn out to have no temperatures.

## More details

<details>
<summary>

### Which years count (Germany)

</summary>

A year counts for a measure only if every side has a value for all twelve of its months. A month that is missing at one station takes the year out for all of them, so within a measure the figures of all stations rest on the same years. Each measure is counted on its own, and a row with fewer years says so: in the example, the sunshine rests on 29 years, as one month is missing in Munich.

**Shared years**, above the table, is the count of the measure that has the most.
Frost days and summer days beside an estimate rest on the years of the stations alone, and their row says how many
where that differs.

A figure needs at least 20 shared years. With fewer the row shows a dash. Where three or four sides leave no measure with 20 shared years, and leaving one side out is enough to change that, the page names it and offers to compare without it.

</details>

<details>
<summary>

### Places

</summary>

A town has no measurements of its own, and neither has your position. Under a town in Germany you can choose between **Nearby station**, the default, and **Estimate for this place** (see below). Switching to the estimate and back returns to the station you had chosen under the town. The closest DWD station within 50 km that still reports, and has at least 20 full years of the years you ask for, stands for it. The page names it with its distance and its height. Under a town it also lists the stations nearby, and **Use** takes another. Where a closer station was passed over for its short record, the page says so. If none has that many years, the closest is used and the page says that most figures will be missing. If no station is within 50 km, the page names the nearest and leaves the choice to you.

The place search works as in the other tools: see [Places in the tools](search-and-settings.md#places-in-the-tools). For **Save place**, see [Saved places](search-and-settings.md#saved-places).

</details>

<details>
<summary>

### An estimate for a place (Germany)

</summary>

**Estimate for this place** calculates the values at the town itself from the monthly values of the DWD stations up to 80 km around it ([interpolation](../usage/interpolation.md)). Nothing was measured there: the side is marked **Estimate**, and **Stations used** lists what it was made from. You can put it beside a station or beside another estimate.

- Temperatures, precipitation and sunshine are estimated. Frost days and summer days are not: the estimate's cell says **No estimate** and has no difference, while the stations keep theirs.
- The page does not know the height of a town, and nothing is corrected for height. It warns where the stations used stand more than 300 m apart. In deep valleys and on mountains the temperature can be off by several degrees.
- Where the stations do not lie all around the town, as often on a coast or at a border, there is no estimate, and the page offers the closest station.
- Where an estimate has every month of a year in fewer than 20 years, there is no figure, and the page says why.
- Over very long periods an estimate may reach more stations than the server reads for one request; the page says so, and fewer years help.
- A station within 1 km that has a value gives the estimate its own.
- **Use my location** and a saved place take a station; they have no estimate.

With each station left out in turn and estimated from the others, the median error of the yearly mean temperature was 0.4 K (closest other station: 0.5 K) and the largest 6.9 K, at Garmisch-Partenkirchen, over the 31 of 43 stations where both could be compared. The [method](/methods#compare-estimate) has the rest.

</details>

<details>
<summary>

### On a phone

</summary>

A side that is chosen folds to one line with its station and height; **Change** opens it again. With three or four sides, the table lists the stations one below the other under each measure.

</details>

<details>
<summary>

### Loading and outages

</summary>

A comparison under way can be given up with **Cancel**. If DWD took too long for a station, the page names it and offers **Retry**. If DWD did not deliver every file, the page says that years may be missing for that reason, which is no gap in the record.

</details>

<details>
<summary>

### The link

</summary>

The address keeps the sides in their order, the places, the reference, the years and the view, so a link opens the same comparison. It is what **Share** copies.

</details>

## Questions

<details>
<summary>

### Is the difference only the climate?

</summary>

No. The stations also differ in height and surroundings, and a station may have moved or changed its instruments. No value is adjusted for any of this. **Details** tells the distance and the difference in height, with a rough rule for how much the height alone would do to the temperature.

</details>

<details>
<summary>

### Can I compare stations of other countries?

</summary>

Yes: choose **Worldwide (NOAA)** above the sides. With **Germany (DWD)**, the few stations that have no monthly counts of frost and summer days are left out, and the page says so where a link names one.

</details>

<details>
<summary>

### How exactly are the figures made?

</summary>

The text **How the figures are made** under the comparison says it step by step. The page of [Methods](reference-pages.md#methods) has it too.

</details>
