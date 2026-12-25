Klimatické pruhy, nazývané také pruhy oteplování, ukazují, jak se změnilo klima jedné stanice. Každý pruh je jeden rok: u teploty modrý pro rok chladnější než reference a červený pro teplejší; u srážek hnědý pro rok sušší a modrozelený pro vlhčí. Nástroj je kreslí pro teplotu nebo srážky let stanice Německé meteorologické služby (DWD) a po celém světě pro stanice NOAA GHCN daily, jejichž roky skládá z denních hodnot podle pravidel WMO.

Barvy se řídí metodou Eda Hawkinse: průměr z let 1971 až 2000 je středem stupnice, která na obě strany zahrnuje 2,6 směrodatné odchylky (vypočtené z let 1901 až 2000) v 16 barvách. Počítají se z celého záznamu stanice, takže rok si zachová svou barvu, ať jsou zobrazeny jakékoli roky. Kromě pruhů stránka kreslí sloupce a tabulku každého roku s jeho hodnotou, odchylkou a třídou.

## Příklad

Záznam stanice Hohenpeißenberg (DWD 02290) sahá až do roku 1781: [její pruhy od 1781](/stripes?station=02290&start_year=1781) vedou k poslednímu úplnému roku.

## Otázky

### Proč je rok prázdný?

Rok bez hodnoty zůstává prázdný. U stanice GHCN daily se měsíc počítá, chybí-li nejvýše 10 dní, rok potřebuje všech 12 měsíců a rok, který pravidla nesplní, je mezera.

### Jakou teplotu používají pruhy GHCN daily?

Teplota dne je střed denního maxima a minima, nikoli 24hodinový průměr, a používá se pro každý den záznamu: pro anomálie je stálá metoda důležitější než přesnost jednotlivého dne, protože stálá odchylka se vyruší proti vlastní referenci stanice, kdežto změna metody by se projevila jako falešný skok. Denní průměr (TAVG) používá jen stanice, která nemá žádný den s oběma hodnotami.

### Mohu pruhy stanice ukázat v README nebo na webové stránce?

Ano, jako obrázek: `/stripes.svg?station=02290`. Viz [Vkládání](/docs/web-app/embedding#climate-stripes-as-an-image). Na stránce „Zkopírovat adresu obrázku“ v nabídce „Stáhnout obrázek“ pod pruhy zkopíruje adresu obrázku.

### Jak se volí barvy?

Průměr z let 1971–2000 je středem stupnice, která zahrnuje ±2,6 směrodatné odchylky (vypočtené z let 1901–2000) v 16 barvách, jedna na každých 0,325 směrodatné odchylky (metoda Eda Hawkinse). Pokud má stanice v některém z těchto období příliš málo let, vezme se její průměr nebo její směrodatná odchylka místo toho z celé její řady, což říká řádek pod grafem. Barvy se počítají z celé řady stanice, ne ze zobrazených let, takže rok si zachová svou barvu, ať jsou zobrazeny jakékoli roky. V tabulce třída pojmenovává 16 barev stupnice, jednu na každých 0,325 směrodatné odchylky, v pěti skupinách, od mnohem chladnější po mnohem teplejší (u srážek od mnohem sušší po mnohem vlhčí). Odchylka je vzdálenost od průměru v jednotce hodnoty.

### Co ukazují sloupce a tabulka?

Sloupce kreslí stejné roky jako sloupce: výška každého je odchylka roku od průměru referenčního období, v barvě jeho pruhu. Sloupce se stupnicí přidávají osu pro tuto odchylku v jednotce hodnot a osu let. Tabulka vypíše každý rok s hodnotou, odchylkou a třídou a lze ji uložit jako soubor CSV.
