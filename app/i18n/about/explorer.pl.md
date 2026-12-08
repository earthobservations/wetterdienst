Eksplorator znajduje stacje pogodowe na mapie i odczytuje ich obserwacje bez pisania kodu. Wybierz dostawcę i sieć, potem rozdzielczość, zbiór danych i parametry, a następnie wskaż stacje na mapie. Przeglądarka danych pokazuje wynik jako tabelę i wykres i pobiera go jako CSV, JSON lub GeoJSON. Pod nią szczegóły wartości podają liczbę, minimum, maksimum, średnią i sumę każdego parametru dla każdej wybranej stacji.

Ma trzy tryby. **Stacja** odczytuje pomiary wybranych stacji. **Interpolacja** szacuje wartości punktu na podstawie stacji wokół niego. **Podsumowanie** bierze w każdym znaczniku czasu najbliższą stację, która ma wartość.

## Przykład

Zinnwald-Georgenfeld (stacja 05779) zmierzył deszcz powodzi z sierpnia 2002 roku. [Otwórz jej dobowy opad od 11 do 13 sierpnia 2002](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67.9 mm, 312.0 mm i 26.3 mm.

## Pytania

### Jaka jest różnica między Interpolacją a Podsumowaniem?

Interpolacja szacuje wartości punktu na podstawie stacji wokół niego. Podsumowanie bierze w każdym znaczniku czasu najbliższą stację, która ma wartość. Każdy z trybów daje jedną serię dla punktu, a nie po jednej dla każdej stacji. Zobacz [Interpolacja i podsumowanie](/docs/usage/interpolation).

### Czy jest limit tego, co mogę odczytać?

Eksplorator podlega limitom API REST: odpowiedź ma domyślnie najwyżej 500,000 wierszy, a pobieranie CSV przesyła strumieniowo do 10,000,000. Jeśli wybór jest większy, Eksplorator zaczyna od najnowszego okna, które się mieści, i mówi o tym; wpisane przez ciebie daty zostają zachowane. Zobacz [Duże wybory](/docs/web-app/explorer#large-selections).

### Czy przelicza jednostki?

Stosuje jednostki ustawione w [Ustawieniach](/docs/web-app/search-and-settings#settings-and-units).
