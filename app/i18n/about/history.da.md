Historikken viser, hvad der skete med en vejrstation i løbet af dens levetid: den kan være blevet omdøbt, have skiftet operatør, være blevet flyttet, have fået udskiftet sine instrumenter eller have været gennem perioder med manglende data. Hver ændring er en tidsstemplet post.

Historik er kun tilgængelig for observationsnetværket hos DWD, den tyske vejrtjeneste. Vælg en opløsning og et datasæt for at filtrere stationerne, og vælg derefter en eller flere stationer. Der er fem afsnit: navn (stations- og operatørnavne), parameter (hvad der blev målt, over tid), enhed (instrumenter og metoder), geografi (placering og højde) og manglende data (huller i rækken).

## Eksempel

Hamburg-Fuhlsbüttel er DWD-station 01975: [åbn dens historik](/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975) for det daglige klimaresumé, og læs dens afsnit et efter et.

## Spørgsmål

### Hvorfor har en station en historik?

En station ændrer sig i løbet af sin levetid, og historikken er det, udbyderen udgiver om det. Det er stedet at kigge, når en serie har et spring, som vejret ikke forklarer.

### Hvilke stationer har en?

Kun DWD's observationsnetværk udgiver en i dag. En forespørgsel om et andet netværk besvares som ikke implementeret.

### Kan jeg læse de samme data fra kode?

Ja. Siden beder REST API'et om dem som `GET /api/history`; se [Stationshistorik](/docs/usage/station_history).
