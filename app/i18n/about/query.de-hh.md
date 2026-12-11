De Afraag-Siet föhrt SQL över de Daten vun all Anbeders ut, in dienen Browser, mit DuckDB. Schriev een `SELECT` över Tabellen mit de Naams `wetterdienst`, denn de Anbeder, dat Nettwark un de Tabell: `wetterdienst.dwd.observation.stations` sünd de Stationen vun een Nettwark, un `wetterdienst.dwd.observation.daily.climate_summary` is een Datensatz mit een Spalt för elkeen Parameter. Hang `.long` an för een Reeg för elkeen Weert, mit sien Kwaliteetskennteken. Tieden sünd in UTC.

De Siet liest ut de Afraag, wecke Stationen, Parameter un Datumsangaven se nömmt, fraagt den Server genau dorna mit de sülvigen Anfragen as de Explorer un föhrt den Rest (Joins, Gruppen, Utreken) in'n Browser ut. Dat Ergebnis is een Tabell, een Diagramm oder de Statistik vun ehr Spalten un laat sik as CSV runnerladen.

## Bispill

De Middeltemperatur vun elk Johr vun 1995 bit 2024 in Hamburg-Fuhlsbüttel un Potsdam (dat eerste vun de Bispillen vun de Siet, dat du [op de Siet opmaken](/query) kannst):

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

## Fragen

### Worüm warrt mien Afraag afwiest?

Een Afraag mutt seggen, wecke Stationen se will, mit ehr Kennen, ehren Naam, ehr Regioon oder een Rechteck vun Posietschonen, un bi Beobachten een Tietfinster. De Server warrt nienich na allens fraagt, un nix warrt still afsneden.

### Warrt mien SQL an den Server schickt?

Nee. Schickt warrt blots de Anfragen vun den Plan: wecke Stationen, Parameter un Datumsangaven de Afraag nömmt.

### Wat kann de Afraag nich?

DuckDB laadt keen Verwiederung un liest keen Datei un keen Adress, dorüm gifft dat keen Parquet un keen Tietzoon.

### Wat wiest de Plan unner den Editor?

De Plan unner den Editor wiest, wat de Server fraagt warrt un wat de Browser sülvst deit. Fraagt warrt blots na de Parameter, de de Afraag as Spalten nömmt.
