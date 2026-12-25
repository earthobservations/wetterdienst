Klimaatstrepen, ook opwarmingsstrepen genoemd, laten zien hoe het klimaat van één station is veranderd. Elke streep is één jaar: voor de temperatuur blauw voor een jaar koeler dan de referentie en rood voor een warmer jaar; voor de neerslag bruin voor een droger en blauwgroen voor een natter jaar. Het hulpmiddel tekent ze voor de temperatuur of de neerslag van de jaren van een station van de Duitse weerdienst (DWD), en wereldwijd voor de stations van GHCN daily van NOAA, waarvan het de jaren uit de dagwaarden opbouwt volgens de WMO-regels.

De kleuren volgen de methode van Ed Hawkins: het gemiddelde van 1971 tot 2000 is het midden van de schaal, die naar beide kanten 2,6 standaardafwijkingen (berekend uit 1901 tot 2000) beslaat in 16 kleuren. Ze worden berekend uit de hele reeks van het station, dus een jaar behoudt zijn kleur welke jaren er ook getoond worden. Naast de strepen tekent de pagina staven en een tabel van elk jaar met zijn waarde, afwijking en klasse.

## Voorbeeld

De reeks van Hohenpeißenberg (DWD-station 02290) reikt terug tot 1781: [de strepen vanaf 1781](/stripes?station=02290&start_year=1781) lopen tot het laatste volledige jaar.

## Vragen

### Waarom is een jaar leeg?

Een jaar zonder waarde blijft leeg. Bij een station van GHCN daily telt een maand mee met hooguit 10 ontbrekende dagen, heeft een jaar alle 12 maanden nodig, en is een jaar dat de regels niet haalt een gat.

### Welke temperatuur gebruiken de strepen van GHCN daily?

De temperatuur van een dag is het midden van het maximum en het minimum, geen gemiddelde over 24 uur, en wordt voor elke dag van de reeks gebruikt: voor de afwijkingen telt een vaste methode zwaarder dan de nauwkeurigheid van elke dag, want een constante fout valt weg tegen de eigen referentie van het station, terwijl een wisseling van methode als een valse sprong zou verschijnen. Alleen een station zonder enige dag met beide waarden gebruikt het daggemiddelde (TAVG).

### Kan ik de strepen van een station in een README of op een webpagina tonen?

Ja, als afbeelding: `/stripes.svg?station=02290`. Zie [Insluiten](/docs/web-app/embedding#climate-stripes-as-an-image). Op de pagina kopieert “Afbeeldingsadres kopiëren” in het menu “Afbeelding downloaden” onder de strepen het adres van de afbeelding.

### Hoe worden de kleuren gekozen?

Het gemiddelde van 1971–2000 is het midden van de schaal, die ±2,6 standaardafwijkingen omvat (berekend uit 1901–2000) in 16 kleuren, één voor elke 0,325 standaardafwijking (methode van Ed Hawkins). Heeft een station te weinig jaren in een van deze perioden, dan wordt zijn gemiddelde of zijn spreiding in plaats daarvan uit zijn hele reeks genomen, zoals de regel onder de grafiek zegt. De kleuren worden berekend uit de hele reeks van het station en niet uit de getoonde jaren, zodat een jaar zijn kleur houdt, welke jaren ook worden getoond. In de tabel noemt de klasse de 16 kleuren van de schaal, één per 0,325 standaardafwijking, in vijf groepen, van veel koeler tot veel warmer (bij neerslag van veel droger tot veel natter). De afwijking is de afstand tot het gemiddelde, in de eenheid van de waarde.

### Wat tonen de staven en de tabel?

Staven tekenen dezelfde jaren als staven: de hoogte van elke staaf is de afwijking van het jaar van het gemiddelde van de referentieperiode, in de kleur van zijn streep. Staven met schaal voegt een as voor die afwijking toe, in de eenheid van de waarden, en een as met jaren. Tabel somt elk jaar op met waarde, afwijking en klasse en kan worden opgeslagen als CSV-bestand.
