De Geschiedenis toont wat er met een weerstation is gebeurd tijdens zijn bestaan: het kan zijn hernoemd, van beheerder zijn veranderd, zijn verplaatst, zijn instrumenten vervangen hebben gekregen of perioden met ontbrekende gegevens hebben gehad. Elke wijziging is een record met tijdstempel.

De geschiedenis is alleen beschikbaar voor het waarnemingsnetwerk van de DWD, de Duitse weerdienst. Kies een resolutie en een dataset om de stations te filteren en kies dan een of meer stations. Er zijn vijf secties: naam (namen van station en beheerder), parameter (wat er werd gemeten, in de tijd), apparaat (instrumenten en methoden), geografie (locatie en hoogte) en ontbrekende gegevens (hiaten in de reeks).

## Voorbeeld

Hamburg-Fuhlsbüttel is DWD-station 01975: [open de geschiedenis](/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975) voor de dagelijkse klimaatsamenvatting en lees de secties een voor een.

## Vragen

### Waarom heeft een station een geschiedenis?

Een station verandert tijdens zijn bestaan, en de geschiedenis is wat de aanbieder daarover publiceert. Het is de plek om te kijken wanneer een reeks een sprong heeft die het weer niet verklaart.

### Welke stations hebben er een?

Alleen het waarnemingsnetwerk van de DWD publiceert er vandaag een. Een verzoek voor een ander netwerk wordt beantwoord met niet geïmplementeerd.

### Kan ik dezelfde gegevens uit code lezen?

Ja. De pagina vraagt ze op bij de REST API, als `GET /api/history`; zie [Stationsgeschiedenis](/docs/usage/station_history).
