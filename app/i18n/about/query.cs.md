Stránka Dotaz spouští SQL nad daty každého poskytovatele, ve tvém prohlížeči, pomocí DuckDB. Napiš `SELECT` nad tabulkami, jejichž název začíná `wetterdienst` a pokračuje poskytovatelem, sítí a tabulkou: `wetterdienst.dwd.observation.stations` jsou stanice sítě a `wetterdienst.dwd.observation.daily.climate_summary` je datová sada se sloupcem pro každý parametr. Přidej `.long` pro řádek na každou hodnotu s jejími příznaky kvality. Časy jsou v UTC.

Stránka z dotazu zjistí, které stanice, parametry a data jmenuje, požádá server přesně o ně, a to stejnými požadavky, jaké posílá Průzkumník, a zbytek (spojení, seskupení, výpočty) provede v prohlížeči. Výsledek je tabulka, graf nebo statistiky jeho sloupců a stáhne se jako CSV.

## Příklad

Průměrná teplota každého roku od 1995 do 2024 ve stanicích Hamburg-Fuhlsbüttel a Potsdam (první z příkladů stránky, který můžeš [otevřít na stránce](/query)):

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

## Otázky

### Proč je můj dotaz odmítnut?

Dotaz musí říct, které stanice chce, podle jejich identifikátoru, názvu, regionu nebo obdélníku poloh, a u pozorování také časové okno. Od serveru se nikdy nežádá všechno a nic se tiše neořezává.

### Posílá se moje SQL na server?

Ne. Posílají se jen požadavky plánu: které stanice, parametry a data dotaz jmenuje.

### Co dotaz neumí?

DuckDB nenačítá žádné rozšíření a nečte žádný soubor ani adresu, takže není Parquet ani časové pásmo.

### Co ukazuje plán pod editorem?

Plán pod editorem ukazuje, co se od serveru žádá a co prohlížeč dělá sám. Žádají se jen parametry, které dotaz jmenuje jako sloupce.
