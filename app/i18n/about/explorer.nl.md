De Verkenner vindt weerstations op een kaart en leest hun waarnemingen, zonder code te schrijven. Kies een aanbieder en een netwerk, dan een resolutie, een dataset en parameters, en kies daarna stations op de kaart. Een gegevensviewer toont het resultaat als tabel en grafiek en downloadt het als CSV, JSON of GeoJSON. Eronder geven de waardedetails het aantal, het minimum, het maximum, het gemiddelde en de som van elke parameter voor elk station dat je koos.

Er zijn drie modi. **Station** leest de metingen van de stations die je kiest. **Interpolatie** schat de waarden van een punt uit de stations eromheen. **Samenvatting** neemt bij elk tijdstip het dichtstbijzijnde station dat een waarde heeft.

## Voorbeeld

Zinnwald-Georgenfeld (station 05779) mat de regen van de overstroming van augustus 2002. [Open de dagelijkse neerslag van 11 tot 13 augustus 2002](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67,9 mm, 312,0 mm en 26,3 mm.

## Vragen

### Wat is het verschil tussen Interpolatie en Samenvatting?

Interpolatie schat de waarden van een punt uit de stations eromheen. Samenvatting neemt bij elk tijdstip het dichtstbijzijnde station dat een waarde heeft. Elk geeft één reeks voor het punt, niet één voor elk station. Zie [Interpolatie en samenvatting](/docs/usage/interpolation).

### Is er een grens aan wat ik kan lezen?

De Verkenner houdt zich aan de grenzen van de REST API: een antwoord telt standaard hooguit 500.000 rijen, en een CSV-download streamt tot 10.000.000. Waar een selectie groter is, begint de Verkenner met het nieuwste venster dat past en zegt dat; datums die je typt blijven behouden. Zie [Grote selecties](/docs/web-app/explorer#large-selections).

### Rekent hij eenheden om?

Hij volgt de eenheden die je instelt bij de [Instellingen](/docs/web-app/search-and-settings#settings-and-units).

### Zijn er tips voor het gebruik?

Wissel tussen modi en selecteer stations op de kaart of voer een handmatige locatie in voor interpolatie/samenvatting. Geef een datumbereik op wanneer dat vereist is (interpolatie, samenvatting of hogeresolutiegegevens). Hogefrequentieresoluties (1/5/10 minuten) leveren veel waarden op — beperk het datumbereik om de aanvragen redelijk te houden. Als je van plan bent te exporteren, bekijk dan de grootte van het resultaat in de gegevensviewer en verminder zo nodig stations/parameters of het bereik. Gebruik de instellingen om eenheidsconversie, de vorm van het resultaat (lang/breed) en de interpolatie-/samenvattingsopties te beheren. Zowel interpolatie als samenvatting houden rekening met de afstand van nabijgelegen stations en afstanden per parameter — pas deze aan onder Geavanceerde instellingen voor betere schattingen. Zie voor gedetailleerde voorbeelden en API-equivalenten de documentatie of de REST-API-pagina.
