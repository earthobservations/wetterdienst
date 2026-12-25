Klimastreifen, auch Wärmestreifen genannt, zeigen, wie sich das Klima einer Station verändert hat. Jeder Streifen ist ein Jahr: für die Temperatur blau für ein Jahr, das kühler war als die Referenz, und rot für ein wärmeres; für den Niederschlag braun für ein trockeneres und blaugrün für ein feuchteres Jahr. Das Werkzeug zeichnet sie für die Temperatur oder für den Niederschlag der Jahre einer Station des Deutschen Wetterdienstes (DWD) und weltweit für die Stationen von NOAA GHCN daily, deren Jahre es nach den Regeln der WMO aus den Tageswerten bildet.

Die Farben folgen der Methode von Ed Hawkins: Der Mittelwert von 1971 bis 2000 ist die Mitte der Skala, die nach beiden Seiten 2,6 Standardabweichungen (berechnet aus 1901 bis 2000) in 16 Farben umfasst. Die Farben werden aus der gesamten Reihe der Station berechnet, daher behält ein Jahr seine Farbe, egal welche Jahre gezeigt werden. Neben den Streifen zeichnet die Seite Balken und eine Tabelle jedes Jahres mit Wert, Abweichung und Klasse.

## Beispiel

Die Reihe von Hohenpeißenberg (DWD-Station 02290) reicht bis 1781 zurück: [Die Streifen ab 1781](/stripes?station=02290&start_year=1781) laufen bis zum letzten vollständigen Jahr.

## Fragen

### Warum ist ein Jahr leer?

Ein Jahr ohne Wert bleibt leer. Bei einer Station von GHCN daily zählt ein Monat mit höchstens 10 fehlenden Tagen, ein Jahr braucht alle 12 Monate, und ein Jahr, das die Regeln nicht erfüllt, ist eine Lücke.

### Welche Temperatur verwenden die Streifen von GHCN daily?

Die Temperatur eines Tages ist die Mitte aus Höchst- und Tiefstwert, kein 24-Stunden-Mittel, und sie wird für jeden Tag der Zeitreihe verwendet: Für die Abweichungen zählt eine gleichbleibende Methode mehr als die Genauigkeit des einzelnen Tages, denn ein gleichbleibender Fehler hebt sich gegen den eigenen Bezugswert der Station auf, während ein Methodenwechsel als falscher Sprung erschiene. Nur eine Station ohne Tag mit beiden Werten nutzt das Tagesmittel (TAVG).

### Kann ich die Streifen einer Station in einer README oder auf einer Webseite zeigen?

Ja, als Bild: `/stripes.svg?station=02290`. Siehe [Einbetten](/docs/web-app/embedding#climate-stripes-as-an-image). Auf der Seite kopiert „Bildadresse kopieren“ im Menü „Bild herunterladen“ unter den Streifen die Adresse des Bildes.

### Wie werden die Farben gewählt?

Das Mittel von 1971–2000 ist die Mitte der Skala, die ±2,6 Standardabweichungen (berechnet aus 1901–2000) in 16 Farben umfasst, eine für je 0,325 Standardabweichungen (Methode von Ed Hawkins). Hat eine Station in einem dieser Zeiträume zu wenige Jahre, werden ihr Mittel oder ihre Streuung stattdessen aus ihrer gesamten Zeitreihe genommen, was die Zeile unter dem Diagramm sagt. Die Farben werden aus der gesamten Zeitreihe der Station berechnet, nicht aus den gezeigten Jahren; ein Jahr behält also seine Farbe, welche Jahre auch gezeigt werden. In der Tabelle fasst die Klasse die 16 Farben der Skala, eine je 0,325 Standardabweichungen, in fünf Gruppen zusammen, von viel kühler bis viel wärmer (beim Niederschlag von viel trockener bis viel nasser). Die Abweichung ist der Abstand zum Mittel in der Einheit des Werts.

### Was zeigen die Balken und die Tabelle?

Balken zeichnen dieselben Jahre als Balken: Die Höhe jedes Balkens ist die Abweichung des Jahres vom Mittel der Bezugsperiode, in der Farbe seines Streifens. Balken mit Skala ergänzt eine Achse für diese Abweichung in der Einheit der Werte und eine Jahresachse. Tabelle listet jedes Jahr mit Wert, Abweichung und Klasse auf und speichert sie als CSV-Datei.
