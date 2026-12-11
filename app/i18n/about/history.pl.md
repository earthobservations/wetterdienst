Historia pokazuje, co działo się ze stacją pogodową w ciągu jej istnienia: mogła zostać przemianowana, zmienić operatora, zostać przeniesiona, mieć wymienione przyrządy lub przejść przez okresy braku danych. Każda zmiana to wpis ze znacznikiem czasu.

Historia jest dostępna tylko dla sieci obserwacyjnej DWD, Niemieckiej Służby Meteorologicznej. Wybierz rozdzielczość i zbiór danych, aby przefiltrować stacje, a następnie wybierz jedną lub więcej stacji. Dostępnych jest pięć sekcji: nazwa (nazwy stacji i operatora), parametr (co mierzono, w czasie), urządzenie (przyrządy i metody), geografia (położenie i wysokość) oraz brakujące dane (luki w zapisie).

## Przykład

Hamburg-Fuhlsbüttel to stacja DWD 01975: [otwórz jej historię](/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975) dla dobowego podsumowania klimatycznego i czytaj jej sekcje po kolei.

## Pytania

### Dlaczego stacja ma historię?

Stacja zmienia się w ciągu swojego istnienia, a historia jest tym, co dostawca o tym publikuje. To miejsce, w którym warto szukać, gdy seria ma skok, którego pogoda nie tłumaczy.

### Które stacje ją mają?

Dziś publikuje ją tylko sieć obserwacyjna DWD. Żądanie dla innej sieci kończy się odpowiedzią, że nie jest zaimplementowane.

### Czy mogę odczytać te same dane z kodu?

Tak. Strona prosi o nie REST API jako `GET /api/history`; zobacz [Historia stacji](/docs/usage/station_history).
