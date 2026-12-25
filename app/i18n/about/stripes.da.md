Klimastriber, også kaldet opvarmningsstriber, viser, hvordan klimaet på én station har ændret sig. Hver stribe er ét år: for temperaturen blå for et år køligere end referencen og rød for et varmere; for nedbøren brun for et tørrere og blågrøn for et vådere år. Værktøjet tegner dem for temperaturen eller nedbøren i årene for en station hos den tyske vejrtjeneste (DWD) og over hele verden for stationerne i NOAA's GHCN daily, hvis år det opbygger af døgnværdierne efter WMO's regler.

Farverne følger Ed Hawkins' metode: gennemsnittet for 1971 til 2000 er skalaens midte, som spænder over 2,6 standardafvigelser (beregnet ud fra 1901 til 2000) til begge sider i 16 farver. De beregnes ud fra stationens hele række, så et år beholder sin farve, uanset hvilke år der vises. Ud over striberne tegner siden søjler og en tabel over hvert år med dets værdi, afvigelse og klasse.

## Eksempel

Rækken for Hohenpeißenberg (DWD-station 02290) rækker tilbage til 1781: [dens striber fra 1781](/stripes?station=02290&start_year=1781) løber til det sidste hele år.

## Spørgsmål

### Hvorfor er et år tomt?

Et år uden værdi efterlades tomt. For en station i GHCN daily tæller en måned med højst 10 manglende dage, et år kræver alle 12 måneder, og et år, der ikke opfylder reglerne, er et hul.

### Hvilken temperatur bruger striberne fra GHCN daily?

Dagens temperatur er midtpunktet mellem højeste og laveste temperatur, ikke et 24-timers gennemsnit, og den bruges for hver dag i rækken: for afvigelserne betyder en fast metode mere end nøjagtigheden af den enkelte dag, fordi en fast skævhed udlignes mod stationens egen reference, mens et skift af metode ville vise sig som et falsk spring. Kun en station uden nogen dag med begge værdier bruger døgnmiddelet (TAVG).

### Kan jeg vise en stations striber i en README eller på en hjemmeside?

Ja, som et billede: `/stripes.svg?station=02290`. Se [Indlejring](/docs/web-app/embedding#climate-stripes-as-an-image). På siden kopierer “Kopiér billedadresse” i menuen “Download billede” under striberne billedets adresse.

### Hvordan vælges farverne?

Gennemsnittet af 1971–2000 er skalaens midte, som spænder over ±2,6 standardafvigelser (beregnet ud fra 1901–2000) i 16 farver, én for hver 0,325 standardafvigelse (Ed Hawkins' metode). Har en station for få år i en af disse perioder, tages dens gennemsnit eller dens spredning i stedet fra hele rækken, hvilket linjen under diagrammet siger. Farverne beregnes ud fra stationens hele række og ikke ud fra de viste år, så et år beholder sin farve, uanset hvilke år der vises. I tabellen navngiver klassen skalaens 16 farver, én for hver 0,325 standardafvigelse, i fem grupper, fra meget køligere til meget varmere (for nedbør fra meget tørrere til meget vådere). Afvigelsen er afstanden til gennemsnittet i værdiens enhed.

### Hvad viser søjlerne og tabellen?

Søjler tegner de samme år som søjler: højden af hver er årets afvigelse fra gennemsnittet af referenceperioden, i farven på dens stribe. Søjler med skala tilføjer en akse for denne afvigelse i værdiernes enhed og en årsakse. Tabel viser hvert år med værdi, afvigelse og klasse og kan gemmes som en CSV-fil.
