D'Ufro-Säit féiert SQL iwwer d'Daten vun allen Ubidder aus, an dengem Browser, mat DuckDB. Schreif e `SELECT` iwwer Tabelle mat den Nimm `wetterdienst`, dann den Ubidder, d'Netzwierk an d'Tabell: `wetterdienst.dwd.observation.stations` sinn d'Statioune vun engem Netzwierk, a `wetterdienst.dwd.observation.daily.climate_summary` ass en Datesaz mat enger Kolonn fir all Parameter. Hänk `.long` un fir eng Zeil fir all Wäert, mat senge Qualitéitsmarkéierungen. D'Zäite sinn an UTC.

D'Säit liest aus der Ufro, wéi eng Statiounen, Parameter an Datumer si nennt, freet de Server genee dorno mat deene selwechten Ufroe wéi den Explorer a féiert de Rescht (Joins, Gruppen, Berechnungen) am Browser aus. D'Resultat ass eng Tabell, en Diagramm oder d'Statistik vu senge Kolonnen an et léisst sech als CSV eroflueden.

## Beispill

D'Duerchschnëttstemperatur vun all Joer vun 1995 bis 2024 zu Hamburg-Fuhlsbüttel a Potsdam (dat éischt vun de Beispiller vun der Säit, dat du [op der Säit opmaache](/query) kanns):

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

## Froen

### Firwat gëtt meng Ufro ofgeleent?

Eng Ufro muss soen, wéi eng Statioune si wëll, mat hirer Kennung, hirem Numm, hirer Regioun oder engem Rechteck vu Positiounen, a bei Observatiounen en Zäitfënster. De Server gëtt ni no allem gefrot, an näischt gëtt roueg ofgeschnidden.

### Gëtt mäi SQL un de Server geschéckt?

Nee. Geschéckt ginn just d'Ufroe vum Plang: wéi eng Statiounen, Parameter an Datumer d'Ufro nennt.

### Wat kann d'Ufro net?

DuckDB lued keng Erweiderung a liest keng Datei a keng Adress, dofir gëtt et kee Parquet a keng Zäitzon.

### Wat weist de Plang ënnert dem Editor?

De Plang ënnert dem Editor weist, wat de Server gefrot gëtt a wat de Browser selwer mécht. Gefrot ginn nëmmen d'Parameter, déi d'Ufro als Kolonnen nennt.
