De pagina Zoekopdracht voert SQL uit over de gegevens van elke aanbieder, in je browser, met DuckDB. Schrijf een `SELECT` over tabellen die `wetterdienst` heten, dan de aanbieder, het netwerk en de tabel: `wetterdienst.dwd.observation.stations` zijn de stations van een netwerk, en `wetterdienst.dwd.observation.daily.climate_summary` is een dataset met een kolom voor elke parameter. Voeg `.long` toe voor een rij per waarde, met zijn kwaliteitsvlaggen. Tijden zijn in UTC.

De pagina leest uit de zoekopdracht welke stations, parameters en datums ze noemt, vraagt precies die bij de server op met dezelfde verzoeken als de Verkenner doet, en voert de rest (joins, groepen, berekeningen) in de browser uit. Het resultaat is een tabel, een grafiek of de statistieken van de kolommen, en wordt gedownload als CSV.

## Voorbeeld

De gemiddelde temperatuur van elk jaar van 1995 tot 2024 in Hamburg-Fuhlsbüttel en Potsdam (het eerste van de voorbeelden van de pagina, dat je [op de pagina kunt openen](/query)):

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

## Vragen

### Waarom wordt mijn zoekopdracht geweigerd?

Een zoekopdracht moet zeggen welke stations ze wil, met hun id, naam, regio of een rechthoek van posities, en bij waarnemingen een tijdvenster. De server wordt nooit om alles gevraagd en er wordt niets stilzwijgend afgekapt.

### Wordt mijn SQL naar de server gestuurd?

Nee. Alleen de verzoeken van het plan worden verstuurd: welke stations, parameters en datums de zoekopdracht noemt.

### Wat kan de zoekopdracht niet?

DuckDB laadt geen extensie en leest geen bestand of adres, dus er is geen Parquet en geen tijdzone.

### Wat toont het plan onder de editor?

Het plan onder de editor laat zien wat de server wordt gevraagd en wat de browser zelf doet. Alleen de parameters die de zoekopdracht als kolommen noemt, worden opgevraagd.
