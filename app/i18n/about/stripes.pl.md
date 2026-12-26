Paski klimatyczne, zwane też paskami ocieplenia, pokazują, jak zmienił się klimat jednej stacji. Każdy pasek to jeden rok: dla temperatury niebieski dla roku chłodniejszego niż odniesienie i czerwony dla cieplejszego; dla opadu brązowy dla roku suchszego i zielononiebieski dla wilgotniejszego. Narzędzie rysuje je dla temperatury lub opadu w kolejnych latach stacji Niemieckiej Służby Meteorologicznej (DWD) oraz, na całym świecie, dla stacji NOAA GHCN daily, których lata buduje z wartości dobowych według zasad WMO.

Kolory wynikają z metody Eda Hawkinsa: średnia z lat 1971 do 2000 jest środkiem skali, która w każdą stronę obejmuje 2,6 odchylenia standardowego (obliczonego z lat 1901 do 2000) w 16 kolorach. Są obliczane z całego zapisu stacji, więc rok zachowuje swój kolor niezależnie od tego, jakie lata są pokazane. Oprócz pasków strona rysuje słupki i tabelę każdego roku z jego wartością, anomalią i klasą.

## Przykład

Zapis Hohenpeißenberg (stacja DWD 02290) sięga 1781 roku: [jej paski od 1781](/stripes?station=02290&start_year=1781) biegną do ostatniego pełnego roku.

## Pytania

### Dlaczego rok jest pusty?

Rok bez wartości zostaje pusty. W przypadku stacji GHCN daily miesiąc jest liczony, gdy brakuje najwyżej 10 dni, rok potrzebuje wszystkich 12 miesięcy, a rok, który nie spełnia zasad, jest luką.

### Jakiej temperatury używają paski GHCN daily?

Temperatura doby to środek między jej maksimum i minimum, a nie średnia z 24 godzin, i jest używana dla każdej doby zapisu: dla anomalii stała metoda znaczy więcej niż dokładność pojedynczej doby, bo stały błąd systematyczny znosi się względem własnej wartości odniesienia stacji, podczas gdy zmiana metody wyglądałaby jak fałszywy skok. Tylko stacja bez żadnej doby z obiema wartościami używa średniej dobowej (TAVG).

### Czy mogę pokazać paski stacji w README lub na stronie internetowej?

Tak, jako obraz: `/stripes.svg?station=02290`. Zobacz [Osadzanie](/docs/web-app/embedding#climate-stripes-as-an-image). Na stronie „Skopiuj adres obrazu” w menu „Pobierz obraz” pod paskami kopiuje adres obrazu.

### Jak dobierane są kolory?

Średnia z lat 1971–2000 jest środkiem skali, która obejmuje ±2,6 odchylenia standardowego (obliczonego z lat 1901–2000) w 16 kolorach, po jednym na każde 0,325 odchylenia standardowego (metoda Eda Hawkinsa). Jeśli stacja ma zbyt mało lat w jednym z tych okresów, jej średnia lub jej rozrzut są zamiast tego brane z całego jej szeregu, co mówi wiersz pod wykresem. Kolory są obliczane z całego szeregu stacji, a nie z pokazanych lat, więc rok zachowuje swój kolor niezależnie od tego, jakie lata są pokazane. W tabeli klasa nazywa 16 kolorów skali, po jednym na każde 0,325 odchylenia standardowego, w pięciu grupach, od znacznie chłodniejszego do znacznie cieplejszego (dla opadów od znacznie suchszego do znacznie bardziej wilgotnego). Anomalia to odległość od średniej w jednostce wartości.

### Co pokazują słupki i tabela?

Słupki rysują te same lata jako słupki: wysokość każdego to różnica roku względem średniej z okresu odniesienia, w kolorze jego paska. Słupki ze skalą dodają oś tej różnicy, w jednostce wartości, i oś lat. Tabela wylicza każdy rok z wartością, anomalią i klasą i można ją zapisać jako plik CSV.
