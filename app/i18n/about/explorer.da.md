Udforskeren finder vejrstationer på et kort og læser deres observationer uden at skrive kode. Vælg en udbyder og et netværk, så en opløsning, et datasæt og parametre, og vælg derefter stationer på kortet. En dataviser viser resultatet som en tabel og et diagram og henter det som CSV, JSON eller GeoJSON. Under den giver værdidetaljerne antal, minimum, maksimum, gennemsnit og sum for hver parameter for hver station, du valgte.

Den har tre tilstande. **Station** læser målingerne fra de stationer, du vælger. **Interpolation** estimerer værdierne for et punkt ud fra stationerne omkring det. **Opsummering** tager ved hvert tidspunkt den nærmeste station, der har en værdi.

## Eksempel

Zinnwald-Georgenfeld (station 05779) målte regnen fra oversvømmelsen i august 2002. [Åbn dens daglige nedbør fra 11. til 13. august 2002](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67,9 mm, 312,0 mm og 26,3 mm.

## Spørgsmål

### Hvad er forskellen på Interpolation og Opsummering?

Interpolation estimerer værdierne for et punkt ud fra stationerne omkring det. Opsummering tager ved hvert tidspunkt den nærmeste station, der har en værdi. Hver giver én serie for punktet, ikke én for hver station. Se [Interpolation og opsummering](/docs/usage/interpolation).

### Er der en grænse for, hvad jeg kan læse?

Udforskeren holder sig til REST API'ets grænser: et svar er som standard højst 500.000 rækker, og en CSV-download streamer op til 10.000.000. Hvor et valg er større, begynder Udforskeren med det nyeste vindue, der passer, og siger det; datoer, du skriver, bevares. Se [Store valg](/docs/web-app/explorer#large-selections).

### Omregner den enheder?

Den følger de enheder, du indstiller i [Indstillinger](/docs/web-app/search-and-settings#settings-and-units).

### Er der tips til brugen?

Skift mellem tilstande, og vælg stationer på kortet eller indtast en manuel placering til interpolation/opsummering. Angiv et datointerval, når det kræves (interpolation, opsummering eller højopløsningsdata). Højfrekvensopløsninger (1/5/10 minutter) producerer mange værdier — begræns datointervallet for at holde forespørgslerne rimelige. Hvis du planlægger at eksportere, så forhåndsvis resultatets størrelse i datafremviseren og reducer stationer/parametre eller interval om nødvendigt. Brug indstillingerne til at styre enhedskonvertering, resultatets form (lang/bred) og interpolations-/opsummeringsmuligheder. Både interpolation og opsummering respekterer afstanden til nærliggende stationer og afstande pr. parameter — juster dem under Avancerede indstillinger for bedre estimater. For detaljerede eksempler og API-ækvivalenter, se dokumentationen eller REST-API-siden.
