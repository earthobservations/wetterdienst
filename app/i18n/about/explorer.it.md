L'Esploratore trova le stazioni meteo su una mappa e legge le loro osservazioni, senza scrivere codice. Scegli un fornitore e una rete, poi una risoluzione, un dataset e dei parametri, quindi seleziona le stazioni sulla mappa. Un visualizzatore di dati mostra il risultato come tabella e come grafico e lo scarica come CSV, JSON o GeoJSON. Sotto, i dettagli dei valori danno il conteggio, il minimo, il massimo, la media e la somma di ogni parametro per ogni stazione che hai scelto.

Ha tre modalità. **Stazione** legge le misurazioni delle stazioni che selezioni. **Interpolazione** stima i valori di un punto dalle stazioni che lo circondano. **Sintesi** prende, a ogni marca temporale, la stazione più vicina che ha un valore.

## Esempio

Zinnwald-Georgenfeld (stazione 05779) misurò la pioggia dell'alluvione dell'agosto 2002. [Apri le sue precipitazioni giornaliere dall'11 al 13 agosto 2002](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67,9 mm, 312,0 mm e 26,3 mm.

## Domande

### Qual è la differenza tra Interpolazione e Sintesi?

Interpolazione stima i valori di un punto dalle stazioni che lo circondano. Sintesi prende la stazione più vicina che ha un valore a ogni marca temporale. Ognuna dà una serie per il punto, non una per ogni stazione. Vedi [Interpolazione e Sintesi](/docs/usage/interpolation).

### C'è un limite a ciò che posso leggere?

L'Esploratore è soggetto ai limiti della REST API: una risposta ha al massimo 500.000 righe per impostazione predefinita, e un download CSV ne trasmette fino a 10.000.000. Dove una selezione è più grande, l'Esploratore parte dalla finestra più recente che ci sta e lo dice; le date che scrivi vengono mantenute. Vedi [Selezioni grandi](/docs/web-app/explorer#large-selections).

### Converte le unità?

Segue le unità che imposti nelle [Impostazioni](/docs/web-app/search-and-settings#settings-and-units).

### Ci sono consigli per l'uso?

Passa da una modalità all'altra e seleziona le stazioni sulla mappa o inserisci una posizione manuale per l'interpolazione/la sintesi. Indica un intervallo di date quando richiesto (interpolazione, sintesi o dati ad alta risoluzione). Le risoluzioni ad alta frequenza (1/5/10 minuti) producono molti valori: limita l'intervallo di date per mantenere richieste ragionevoli. Se prevedi di esportare, visualizza in anteprima la dimensione del risultato nel visualizzatore di dati e riduci le stazioni/i parametri o l'intervallo se necessario. Usa le impostazioni per controllare la conversione delle unità, la forma del risultato (lungo/largo) e le opzioni di interpolazione/sintesi. Sia l'interpolazione sia la sintesi rispettano la distanza delle stazioni vicine e le distanze per parametro: regolale nelle Impostazioni avanzate per stime migliori. Per esempi dettagliati e i loro equivalenti API, consulta la documentazione o la pagina dell'API REST.
