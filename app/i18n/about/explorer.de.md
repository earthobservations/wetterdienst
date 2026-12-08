Der Explorer findet Wetterstationen auf einer Karte und liest ihre Beobachtungen, ohne dass du Code schreibst. Wähle einen Anbieter und ein Netzwerk, dann eine Auflösung, einen Datensatz und Parameter, und wähle danach Stationen auf der Karte aus. Ein Datenbetrachter zeigt das Ergebnis als Tabelle und als Diagramm und lädt es als CSV, JSON oder GeoJSON herunter. Darunter geben die Wertedetails für jeden Parameter und jede ausgewählte Station die Anzahl, das Minimum, das Maximum, den Mittelwert und die Summe an.

Er hat drei Modi. **Station** liest die Messungen der Stationen, die du auswählst. **Interpolation** schätzt die Werte eines Punktes aus den Stationen um ihn herum. **Zusammenfassung** nimmt zu jedem Zeitstempel die nächste Station, die einen Wert hat.

## Beispiel

Zinnwald-Georgenfeld (Station 05779) hat den Regen der Flut vom August 2002 gemessen. [Öffne den Tagesniederschlag vom 11. bis 13. August 2002](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67,9 mm, 312,0 mm und 26,3 mm.

## Fragen

### Was ist der Unterschied zwischen Interpolation und Zusammenfassung?

Interpolation schätzt die Werte eines Punktes aus den Stationen um ihn herum. Zusammenfassung nimmt zu jedem Zeitstempel die nächste Station, die einen Wert hat. Jede liefert eine Reihe für den Punkt, nicht eine für jede Station. Siehe [Interpolation & Zusammenfassung](/docs/usage/interpolation).

### Gibt es ein Limit für das, was ich lesen kann?

Der Explorer hält die Limits der REST API ein: Eine Antwort hat standardmäßig höchstens 500.000 Zeilen, und ein CSV-Download liefert bis zu 10.000.000 im Stream. Ist eine Auswahl größer, beginnt der Explorer mit dem neuesten Fenster, das passt, und sagt es dir; Daten, die du eintippst, bleiben erhalten. Siehe [Große Auswahlen](/docs/web-app/explorer#large-selections).

### Rechnet er Einheiten um?

Er folgt den Einheiten, die du in den [Einstellungen](/docs/web-app/search-and-settings#settings-and-units) festlegst.

### Gibt es Tipps zur Nutzung?

Wechsle zwischen den Modi und wähle Stationen auf der Karte oder gib einen Ort für Interpolation/Zusammenfassung ein. Gib bei Bedarf einen Zeitraum an (Interpolation, Zusammenfassung oder hochaufgelöste Daten). Hohe Auflösungen (1/5/10 Minuten) erzeugen viele Werte – grenze den Zeitraum ein, damit Abfragen überschaubar bleiben. Vor dem Export: Prüfe die Ergebnisgröße in der Datenansicht und reduziere bei Bedarf Stationen, Parameter oder Zeitraum. Nutze die Einstellungen, um Einheitenumrechnung, Ergebnisform (lang/breit) und Interpolations-/Zusammenfassungs-Optionen zu steuern. Interpolation und Zusammenfassung berücksichtigen die Entfernung naher Stationen und parameterspezifische Werte – passe diese unter „Erweiterte Einstellungen“ für bessere Schätzungen an. Detaillierte Beispiele und API-Entsprechungen findest du in der Dokumentation oder auf der REST-API-Seite.
