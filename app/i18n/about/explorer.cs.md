Průzkumník najde meteorologické stanice na mapě a přečte jejich pozorování bez psaní kódu. Vyber poskytovatele a síť, pak rozlišení, datovou sadu a parametry a poté vyber stanice na mapě. Prohlížeč dat ukáže výsledek jako tabulku a graf a stáhne ho jako CSV, JSON nebo GeoJSON. Pod ním podrobnosti hodnot udávají počet, minimum, maximum, průměr a součet každého parametru pro každou vybranou stanici.

Má tři režimy. **Stanice** čte měření vybraných stanic. **Interpolace** odhaduje hodnoty bodu ze stanic kolem něj. **Sumarizace** bere v každém časovém okamžiku nejbližší stanici, která má hodnotu.

## Příklad

Zinnwald-Georgenfeld (stanice 05779) naměřila déšť povodně v srpnu 2002. [Otevři její denní srážky od 11. do 13. srpna 2002](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67.9 mm, 312.0 mm a 26.3 mm.

## Otázky

### Jaký je rozdíl mezi Interpolací a Sumarizací?

Interpolace odhaduje hodnoty bodu ze stanic kolem něj. Sumarizace bere v každém časovém okamžiku nejbližší stanici, která má hodnotu. Každá dává pro bod jednu řadu, ne jednu pro každou stanici. Viz [Interpolace a sumarizace](/docs/usage/interpolation).

### Je omezeno, co mohu číst?

Průzkumník se řídí limity REST API: odpověď má ve výchozím stavu nejvýše 500,000 řádků a stažení CSV streamuje až 10,000,000. Kde je výběr větší, Průzkumník začne nejnovějším oknem, které se vejde, a řekne to; data, která napíšeš, zůstanou zachována. Viz [Velké výběry](/docs/web-app/explorer#large-selections).

### Převádí jednotky?

Řídí se jednotkami, které nastavíš v [Nastavení](/docs/web-app/search-and-settings#settings-and-units).
