Die Abfrage-Seite führt SQL über die Daten aller Anbieter aus, in deinem Browser, mit DuckDB. Schreibe ein `SELECT` über Tabellen mit den Namen `wetterdienst`, dann der Anbieter, das Netzwerk und die Tabelle: `wetterdienst.dwd.observation.stations` sind die Stationen eines Netzwerks, und `wetterdienst.dwd.observation.daily.climate_summary` ist ein Datensatz mit einer Spalte für jeden Parameter. Hänge `.long` an für eine Zeile für jeden Wert, mit seinen Qualitätskennungen. Zeiten sind in UTC.

Die Seite liest aus der Abfrage, welche Stationen, Parameter und Zeiträume sie nennt, fragt den Server genau danach mit denselben Anfragen wie der Explorer und führt den Rest (Joins, Gruppen, Berechnungen) im Browser aus. Das Ergebnis ist eine Tabelle, ein Diagramm oder die Statistik seiner Spalten und lässt sich als CSV herunterladen.

## Beispiel

Die Jahresmitteltemperatur jedes Jahres von 1995 bis 2024 in Hamburg-Fuhlsbüttel und Potsdam (das erste der Beispiele der Seite, das du [auf der Seite öffnen](/query) kannst):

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

### Warum wird meine Abfrage abgelehnt?

Eine Abfrage muss sagen, welche Stationen sie will, mit ihrer ID, ihrem Namen, ihrer Region oder einem Rechteck von Positionen, und bei Beobachtungen ein Zeitfenster. Der Server wird nie nach allem gefragt, und nichts wird stillschweigend abgeschnitten.

### Wird mein SQL an den Server gesendet?

Nein. Gesendet werden nur die Anfragen des Plans: welche Stationen, Parameter und Zeiträume die Abfrage nennt.

### Was kann die Abfrage nicht?

DuckDB lädt keine Erweiterung und liest keine Datei und keine Adresse, deshalb gibt es kein Parquet und keine Zeitzone.

### Was zeigt der Plan unter dem Editor?

Der Plan unter dem Editor zeigt, was der Server gefragt wird und was der Browser selbst tut. Abgefragt werden nur die Parameter, die die Abfrage als Spalten nennt.
