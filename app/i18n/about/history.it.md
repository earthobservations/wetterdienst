La Cronologia mostra ciò che è successo a una stazione meteo nel corso della sua vita: può essere stata rinominata, aver cambiato gestore, essere stata spostata, aver visto sostituiti i suoi strumenti o aver attraversato periodi con dati mancanti. Ogni cambiamento è un record con marca temporale.

La cronologia è disponibile solo per la rete di osservazione del DWD, il Servizio meteorologico tedesco. Scegli una risoluzione e un dataset per filtrare le stazioni, poi seleziona una o più stazioni. Sono disponibili cinque sezioni: nome (nomi della stazione e del gestore), parametro (che cosa è stato misurato, nel tempo), dispositivo (strumenti e metodi), geografia (posizione e quota) e dati mancanti (lacune nel registro).

## Esempio

Hamburg-Fuhlsbüttel è la stazione DWD 01975: [apri la sua cronologia](/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975) per il riepilogo climatico giornaliero e leggi le sue sezioni una per una.

## Domande

### Perché una stazione ha una cronologia?

Una stazione cambia nel corso della sua vita, e la cronologia è ciò che il fornitore ne pubblica. È il posto dove guardare quando una serie ha un salto che il tempo non spiega.

### Quali stazioni ne hanno una?

Oggi solo la rete di osservazione del DWD ne pubblica una. A una richiesta per un'altra rete si risponde che non è implementata.

### Posso leggere gli stessi dati dal codice?

Sì. La pagina li chiede alla REST API, come `GET /api/history`; vedi [Cronologia di una stazione](/docs/usage/station_history).
