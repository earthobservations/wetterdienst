Le strisce climatiche, dette anche strisce del riscaldamento, mostrano come è cambiato il clima di una stazione. Ogni striscia è un anno: per la temperatura, blu per un anno più fresco del riferimento e rossa per uno più caldo; per la precipitazione, marrone per un anno più secco e verde acqua per uno più umido. Lo strumento le disegna per la temperatura o per la precipitazione degli anni di una stazione del Servizio meteorologico tedesco (DWD), e in tutto il mondo per le stazioni di GHCN daily di NOAA, di cui costruisce gli anni dai valori giornalieri secondo le regole dell'OMM.

I colori seguono il metodo di Ed Hawkins: la media dal 1971 al 2000 è il centro della scala, che si estende per 2,6 deviazioni standard (calcolate dal 1901 al 2000) da una parte e dall'altra in 16 colori. Sono calcolati dall'intera serie della stazione, quindi un anno mantiene il suo colore qualunque siano gli anni mostrati. Oltre alle strisce, la pagina disegna delle barre e una tabella di ogni anno con il suo valore, la sua anomalia e la sua classe.

## Esempio

La serie di Hohenpeißenberg (stazione DWD 02290) risale al 1781: [le sue strisce dal 1781](/stripes?station=02290&start_year=1781) arrivano fino all'ultimo anno completo.

## Domande

### Perché un anno è vuoto?

Un anno senza valore viene lasciato vuoto. Per una stazione di GHCN daily un mese conta con al massimo 10 giorni mancanti, un anno ha bisogno di tutti i 12 mesi, e un anno che non rispetta le regole è una lacuna.

### Quale temperatura usano le strisce di GHCN daily?

La temperatura di un giorno è il punto medio tra il suo massimo e il suo minimo, non una media di 24 ore, ed è usata per ogni giorno della serie: per le anomalie conta più un metodo costante che l'accuratezza di ogni singolo giorno, perché un errore sistematico costante si annulla rispetto al riferimento proprio della stazione, mentre un cambio di metodo apparirebbe come un falso salto. Solo una stazione senza alcun giorno con entrambi i valori usa la media giornaliera (TAVG).

### Posso mostrare le strisce di una stazione in un README o su una pagina web?

Sì, come immagine: `/stripes.svg?station=02290`. Vedi [Incorporare](/docs/web-app/embedding#climate-stripes-as-an-image). Nella pagina, l’indirizzo dell’immagine si copia con «Copia l'indirizzo dell'immagine» nel menu «Scarica l'immagine» sotto le strisce.

### Come vengono scelti i colori?

La media del 1971–2000 è il centro della scala, che copre ±2,6 deviazioni standard (calcolate su 1901–2000) in 16 colori, uno per ogni 0,325 deviazioni standard (metodo di Ed Hawkins). Se una stazione ha troppo pochi anni in uno di questi periodi, la sua media o la sua dispersione vengono prese invece da tutta la sua serie, come dice la riga sotto il grafico. I colori sono calcolati su tutta la serie della stazione e non sugli anni mostrati, così un anno mantiene il proprio colore qualunque siano gli anni mostrati. Nella tabella, la classe indica in cinque gruppi i 16 colori della scala, uno ogni 0,325 deviazioni standard, da molto più fresco a molto più caldo (per le precipitazioni, da molto più secco a molto più piovoso). L'anomalia è la distanza dalla media, nell'unità del valore.

### Cosa mostrano le barre e la tabella?

Le barre disegnano gli stessi anni come barre: l'altezza di ciascuna è la differenza dell'anno dalla media del periodo di riferimento, nel colore della sua striscia. Barre con scala aggiunge un asse per quella differenza, nell'unità dei valori, e un asse degli anni. Tabella elenca ogni anno con valore, anomalia e classe e si può salvare come file CSV.
