Der Verlauf zeigt, was mit einer Wetterstation im Laufe ihres Lebens geschehen ist: Eine Station kann umbenannt worden sein, den Betreiber gewechselt haben, versetzt worden sein, ihre Instrumente ersetzt bekommen haben oder Zeiten mit fehlenden Daten durchgemacht haben. Jede Änderung ist ein Eintrag mit Zeitstempel.

Der Verlauf ist nur für das Beobachtungsnetzwerk des DWD, des Deutschen Wetterdienstes, verfügbar. Wähle eine Auflösung und einen Datensatz, um die Stationen zu filtern, und wähle dann eine oder mehrere Stationen. Fünf Abschnitte stehen zur Verfügung: Name (Namen von Station und Betreiber), Parameter (was im Lauf der Zeit gemessen wurde), Gerät (Instrumente und Methoden), Geografie (Lage und Höhe) und fehlende Daten (Lücken in der Reihe).

## Beispiel

Hamburg-Fuhlsbüttel ist die DWD-Station 01975: [Öffne ihren Verlauf](/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975) für die tägliche Klimazusammenfassung und lies ihre Abschnitte nacheinander.

## Fragen

### Warum hat eine Station einen Verlauf?

Eine Station verändert sich im Lauf ihres Lebens, und der Verlauf ist das, was der Anbieter davon veröffentlicht. Dort schaust du nach, wenn eine Reihe einen Sprung hat, den das Wetter nicht erklärt.

### Welche Stationen haben einen?

Heute veröffentlicht nur das Beobachtungsnetzwerk des DWD einen. Eine Anfrage für ein anderes Netzwerk wird als nicht implementiert beantwortet.

### Kann ich dieselben Daten aus Code lesen?

Ja. Die Seite fragt die REST API danach, als `GET /api/history`; siehe [Stationsverlauf](/docs/usage/station_history).
