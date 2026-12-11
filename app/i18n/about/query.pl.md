Strona Zapytanie uruchamia SQL na danych każdego dostawcy, w twojej przeglądarce, za pomocą DuckDB. Napisz `SELECT` na tabelach, których nazwa zaczyna się od `wetterdienst`, a potem podaje dostawcę, sieć i tabelę: `wetterdienst.dwd.observation.stations` to stacje sieci, a `wetterdienst.dwd.observation.daily.climate_summary` to zbiór danych z kolumną dla każdego parametru. Dodaj `.long`, aby mieć wiersz dla każdej wartości, z jej znacznikami jakości. Czasy są w UTC.

Strona odczytuje z zapytania, jakie stacje, parametry i daty wskazuje, prosi serwer dokładnie o nie tymi samymi żądaniami, jakie wysyła Eksplorator, a resztę (złączenia, grupowania, obliczenia) wykonuje w przeglądarce. Wynik to tabela, wykres lub statystyki jego kolumn i można go pobrać jako CSV.

## Przykład

Średnia temperatura każdego roku od 1995 do 2024 na stacjach Hamburg-Fuhlsbüttel i Potsdam (pierwszy z przykładów strony, który możesz [otworzyć na stronie](/query)):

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

## Pytania

### Dlaczego moje zapytanie zostaje odrzucone?

Zapytanie musi powiedzieć, jakich stacji chce, przez ich identyfikator, nazwę, region lub prostokąt pozycji, a przy obserwacjach także okno czasu. Serwera nigdy nie prosi się o wszystko i nic nie jest po cichu ucinane.

### Czy mój SQL jest wysyłany do serwera?

Nie. Wysyłane są tylko żądania z planu: jakie stacje, parametry i daty wskazuje zapytanie.

### Czego zapytanie nie potrafi?

DuckDB nie ładuje żadnego rozszerzenia i nie czyta żadnego pliku ani adresu, więc nie ma Parquet ani strefy czasowej.

### Co pokazuje plan pod edytorem?

Plan pod edytorem pokazuje, o co pytany jest serwer i co przeglądarka robi sama. Pobierane są tylko parametry, które zapytanie wymienia jako kolumny.
