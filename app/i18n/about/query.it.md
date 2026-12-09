La pagina Query esegue SQL sui dati di tutti i fornitori, nel tuo browser, con DuckDB. Scrivi una `SELECT` su tabelle chiamate `wetterdienst`, poi il fornitore, la rete e la tabella: `wetterdienst.dwd.observation.stations` sono le stazioni di una rete, e `wetterdienst.dwd.observation.daily.climate_summary` è un dataset con una colonna per ogni parametro. Aggiungi `.long` per una riga per ogni valore, con i suoi indicatori di qualità. Gli orari sono in UTC.

La pagina legge dalla query quali stazioni, parametri e date nomina, chiede al server esattamente quelli con le stesse richieste dell'Esploratore, ed esegue il resto (join, raggruppamenti, calcoli) nel browser. Il risultato è una tabella, un grafico o le statistiche delle sue colonne, e si scarica come CSV.

## Esempio

La temperatura media di ogni anno dal 1995 al 2024 a Hamburg-Fuhlsbüttel e a Potsdam (il primo degli esempi della pagina, che puoi [aprire nella pagina](/query)):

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

## Domande

### Perché la mia query viene rifiutata?

Una query deve dire quali stazioni vuole, con il loro id, il loro nome, la loro regione o un rettangolo di posizioni, e, per le osservazioni, una finestra di tempo. Al server non si chiede mai tutto, e nulla viene tagliato in silenzio.

### Il mio SQL viene inviato al server?

No. Vengono inviate solo le richieste del piano: quali stazioni, parametri e date nomina la query.

### Che cosa non può fare la query?

DuckDB non carica alcuna estensione e non legge alcun file né indirizzo, quindi non ci sono Parquet né fusi orari.

### Cosa mostra il piano sotto l'editor?

Il piano sotto l'editor mostra cosa viene chiesto al server e cosa fa il browser da solo. Vengono richiesti solo i parametri che la query nomina come colonne.
