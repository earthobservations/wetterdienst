Siden Forespørgsel kører SQL på alle udbyderes data, i din browser, med DuckDB. Skriv en `SELECT` over tabeller, hvis navn begynder med `wetterdienst` efterfulgt af udbyderen, netværket og tabellen: `wetterdienst.dwd.observation.stations` er et netværks stationer, og `wetterdienst.dwd.observation.daily.climate_summary` er et datasæt med en kolonne for hver parameter. Tilføj `.long` for en række for hver værdi, med dens kvalitetsflag. Tider er i UTC.

Siden læser i forespørgslen, hvilke stationer, parametre og datoer den nævner, beder serveren om præcis dem med de samme forespørgsler, som Udforskeren stiller, og kører resten (joins, grupper, beregninger) i browseren. Resultatet er en tabel, et diagram eller statistikken for dets kolonner, og hentes som CSV.

## Eksempel

Gennemsnitstemperaturen for hvert år fra 1995 til 2024 i Hamburg-Fuhlsbüttel og Potsdam (det første af sidens eksempler, som du kan [åbne på siden](/query)):

```sql
SELECT year(w.timestamp) AS year, s.name,
       round(avg(w.temperature_air_mean_2m), 2) AS mean_temp
FROM wetterdienst.dwd.observation.daily.climate_summary w
JOIN wetterdienst.dwd.observation.stations s USING (station_id)
WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam')
  AND w.timestamp BETWEEN '1995-01-01' AND '2024-12-31'
GROUP BY ALL
ORDER BY year, s.name
```

## Spørgsmål

### Hvorfor bliver min forespørgsel afvist?

En forespørgsel skal sige, hvilke stationer den vil have, med deres id, navn, region eller et rektangel af positioner, og for observationer et tidsvindue. Serveren bliver aldrig spurgt om alt, og intet skæres stiltiende væk.

### Bliver min SQL sendt til serveren?

Nej. Kun planens forespørgsler sendes: hvilke stationer, parametre og datoer forespørgslen nævner.

### Hvad kan forespørgslen ikke?

DuckDB indlæser ingen udvidelse og læser ingen fil eller adresse, så der er ingen Parquet og ingen tidszone.

### Hvad viser planen under editoren?

Planen under editoren viser, hvad serveren bliver spurgt om, og hvad browseren gør selv. Der bliver kun bedt om de parametre, som forespørgslen nævner som kolonner.
