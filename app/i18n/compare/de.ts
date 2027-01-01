import type { CompareMethodTexts } from './types'

export const compareMethod: CompareMethodTexts = {
  title: 'Stationen oder Orte vergleichen',
  summary: 'Der Vergleich stellt zwei bis vier Stationen über die gemeinsamen Jahre nebeneinander und sagt, was sich außer dem Wetter unterscheidet. Er hat zwei Quellen, die nicht gemischt werden: die Monatswerte des Deutschen Wetterdienstes (DWD) für Deutschland, mit denen er beginnt, und aus den Tageswerten der NOAA gebildete Monate für Stationen weltweit. Er rechnet keinen Wert auf eine andere Höhe um. Für einen Ort in Deutschland kann er auch eine Schätzung am Ort selbst berechnen, die immer als solche gekennzeichnet ist. Das Folgende gilt für die Werte des DWD, wenn nichts anderes gesagt ist; der Abschnitt Weltweit sagt, was dort anders ist.',
  sections: [
    {
      id: 'compare-data',
      title: 'Die Daten',
      paragraphs: [
        'Sieben Größen, alle Monatswerte des DWD selbst: der Mittelwert des Tagesmittels, des Tagesmaximums und des Tagesminimums der Lufttemperatur, der Niederschlag, die Sonnenscheindauer sowie die Zahl der Frosttage und der Sommertage. Die Seite fragt sie beim Server als Gruppen aus einem Jahr und einem Monat ab und übernimmt den Wert eines Monats nur, wenn die Gruppe vollständig ist: Ein Monat, der fehlt oder den die Daten als unvollständig kennzeichnen, ist eine Lücke. Die Werte stehen in den Einheiten, die der Server standardmäßig verwendet: Grad Celsius, Millimeter, Stunden und Tage.',
      ],
    },
    {
      id: 'compare-place',
      title: 'Ein Ort',
      paragraphs: [
        'Ein Ort ist keine Station und hat keine eigenen Messwerte. Wählst du einen Ort oder nutzt du deine Position, vertritt ihn die nächstgelegene Station innerhalb von {reach} km, die noch Werte liefert und deren Reihe mindestens {min} volle Jahre der gewählten Jahre umfasst; die Seite nennt sie mit ihrer Entfernung und ihrer Höhe. Wurde eine nähere Station übergangen, weil ihre Reihe zu kurz ist, sagt die Seite das und nennt sie; hat keine Station in Reichweite genug Jahre, wird die nächste verwendet und die meisten ihrer Zahlen fehlen, was die Seite sagt. Die Reihe wird an den Temperaturen und den Zahlen der Frost- und Sommertage gemessen: Eine Station mit einer längeren Niederschlagsreihe gilt nicht als eine, die die Jahre hat. Eine Station, die du aus der Liste unter dem Ort wählst oder die ein Link nennt, wird bei einer Änderung der Jahre nie ersetzt. Gibt es für einen Ort in Reichweite keine Station, sagt die Seite das, nennt die nächste und verwendet sie nicht. Du kannst eine andere der Stationen in der Nähe des Ortes wählen. Einer Station kann in den gewählten Jahren eine der sieben Größen fehlen: Ihre Zeile hat dann keine Zahl.',
      ],
    },
    {
      id: 'compare-estimate',
      title: 'Eine Schätzung für einen Ort',
      paragraphs: [
        'Für einen Ort in Deutschland kannst du „Schätzwert für diesen Ort“ statt „Station in der Nähe“ wählen, die die Vorgabe bleibt. Der Server interpoliert dann die Monatswerte des DWD der Stationen bis {radius} km rings um den Ort auf den Ort selbst. Dort wird nichts gemessen; die Seite kennzeichnet eine solche Seite als Schätzung und nennt die verwendeten Stationen; welche davon zählen, wechselt von Monat zu Monat. Liegt eine Station höchstens 1 km entfernt und hat sie einen Wert, ist die Schätzung deren Wert. Geschätzt werden Temperaturen, Niederschlag und Sonnenschein; Frost- und Sommertage nicht, weil sich Anzahlen von Tagen nicht interpolieren lassen. Wo die Stationen nicht rings um den Ort liegen, wie oft an einer Küste oder Grenze, gibt es keine Schätzung.',
        'Die Höhe eines Ortes kennt die Seite nicht, deshalb wird kein Wert nach der Höhe korrigiert. Liegen die verwendeten Stationen mehr als {warn} m in der Höhe auseinander, warnt die Seite. In tiefen Tälern und auf Bergen kann die Temperatur einer Schätzung um mehrere Grad abweichen.',
        'Wie weit sie abweicht, wurde an 43 Stationen des DWD gemessen (20 nach Höhe und Umgebung ausgewählt, 24 zufällig gezogen, eine davon in beiden Gruppen), jede einzeln weggelassen: Die Schätzung an ihrem Ort, ohne Höhe berechnet, wurde mit ihren eigenen Werten von 1991 bis 2020 verglichen. 31 davon ließen sich so vergleichen. Von den übrigen 12 hatten 6 keine Schätzung für mindestens 20 volle Jahre (3 davon gar keine), 4 keine andere Station mit ausreichend langer Reihe zum Vergleich und 2 selbst eine zu kurze Reihe. Der mittlere Fehler (Median) des Jahresmittels der Temperatur war 0,4 K, gegenüber 0,5 K der nächsten anderen Station; der größte war 6,9 K, in Garmisch-Partenkirchen im Tal, wo die nächste andere Station, die Zugspitze, um 11,5 K abwich. Der Median des Fehlers der Jahressumme des Niederschlags war 56 mm (7,7 %), gegenüber 95 mm der nächsten anderen Station; der größte 635 mm. Auf den fünf Berggipfeln darunter war die Schätzung schlechter als die nächste Station: im Median 2,6 K gegenüber 1,6 K. Eine Station ist keine Stadt, und Tagesmaximum, Tagesminimum und Sonnenschein wurden so nicht gemessen.',
      ],
    },
    {
      id: 'compare-years',
      title: 'Welche Jahre zählen',
      paragraphs: [
        'Ein Jahr zählt für eine Größe nur, wenn jede verglichene Station für alle zwölf Monate einen Wert hat. Fehlt an einer Station ein Monat, fällt das Jahr für alle weg; so beruhen das Jahr und jeder seiner Monate auf denselben Jahren. Jede Größe wird für sich gezählt: Eine kann weniger Jahre haben als eine andere, und ihre Zeile nennt die Zahl. Die Jahre in der Überschrift sind die meisten, die eine Größe hat. Frosttage und Sommertage neben einer Schätzung gehören nicht dazu: Sie werden allein über die Jahre der Stationen gezählt, und ihre Zeile nennt die Zahl, wo sie abweicht. Eine dritte oder vierte Station kann also nur Jahre wegnehmen: Die Seite sagt dann, wie viele die ersten beiden gemeinsam haben und wie viele mit jeder weiteren Station bleiben.',
        'Das ist strenger als die Regeln der Weltorganisation für Meteorologie für eine Klimanormalperiode, die einige fehlende Werte zulassen. Es ist einfach zu sagen, und die Zahl der Jahre wird gezeigt. Eine lockerere Regel wäre eine eigene Entscheidung.',
      ],
    },
    {
      id: 'compare-figures',
      title: 'Die Zahlen',
      paragraphs: [
        'Die Zahl eines Jahres entsteht aus seinen zwölf Monaten. Bei einer Temperatur ist es der Mittelwert der zwölf Monatsmittel, jeder Monat zählt gleich viel, so bildet der DWD auch seine eigenen Jahreswerte. Bei Niederschlag, Sonnenscheindauer, Frosttagen und Sommertagen ist es die Summe der zwölf Monate. Die Zahl einer Station ist der Mittelwert ihrer Jahreszahlen über die gemeinsamen Jahre, die Zahl eines Monats der Mittelwert dieses Monats über dieselben Jahre.',
        'Eine Seite ist der Bezug, A, sofern du keine andere wählst, und jede andere zeigt ihre Differenz dazu: ihre Zahl minus die des Bezugs. Bei zwei Seiten ist das B − A. Eine Differenz wird aus den Werten vor dem Runden gebildet; sie ist also der Mittelwert der Jahresdifferenzen über die gemeinsamen Jahre. Sie wird nur über Daten gebildet, die alle Stationen haben: Ein fehlender Wert gilt nie als null. Eine Temperaturdifferenz ist eine Zahl in Kelvin.',
      ],
    },
    {
      id: 'compare-few',
      title: 'Wenn es keine Zahl gibt',
      paragraphs: [
        'Eine Zahl braucht mindestens {min} gemeinsame Jahre. Bei weniger zeigt die Tabelle einen Strich, und die Seite nennt die Zahl der gemeinsamen Jahre. Nimmt eine von drei oder vier Seiten die Jahre weg, nennt die Seite sie und bietet an, ohne sie zu vergleichen: Aus weniger wird keine Zahl gebildet. Standard ist die Klimanormalperiode 1991 bis 2020. Du kannst andere Jahre wählen, mindestens {min} und höchstens {max}; das laufende Jahr ist nie vollständig und zählt nie.',
      ],
    },
    {
      id: 'compare-worldwide',
      title: 'Weltweit, mit GHCN der NOAA',
      paragraphs: [
        'Mit der Quelle Weltweit sind die Stationen die des Global Historical Climatology Network, daily, der NOAA. Die NOAA liefert Tageswerte, also bildet wetterdienst die Monate selbst, nach den Regeln der Weltorganisation für Meteorologie für Klimanormalwerte (WMO-No. 1203, Abschnitt 4.4). Ein Monat einer mittleren Temperatur oder einer Zahl von Tagen zählt, wenn höchstens 10 Tage fehlen und nicht mehr als 4 hintereinander. Eine Zahl von Tagen wird von den beobachteten Tagen auf die Tage des Monats hochgerechnet: 7 Frosttage an 21 beobachteten Tagen eines Monats mit 30 Tagen zählen als 10. Eine Niederschlagssumme braucht jeden Tag.',
        'Der Wert eines Monats ist das Mittel dieses Monats über die Jahre, in denen alle Stationen ihn haben; das müssen mindestens 80 % der gewählten Jahre sein, 24 von 30. Der Wert eines Jahres wird aus den zwölf Monatswerten gebildet. Ein Frosttag hat ein Minimum unter 0 °C, ein Sommertag ein Maximum von 25 °C oder mehr.',
        'Sonnenschein gibt es nicht, weil wenige Stationen ihn messen, und keine mittlere Temperatur wird aus den Extremen des Tages geschätzt. Ein Wert, den die Qualitätskontrolle der NOAA als verdächtig gekennzeichnet hat, gilt als fehlend.',
        'Für einen Ort oder deine Position steht die nächste Station bis 50 km, die noch meldet und deren Messreihe für die gefragten Jahre lang genug ist. Die nächste solche Station mit einer Nummer der Weltorganisation für Meteorologie, die eine Wetterstation kennzeichnet, wird stattdessen genommen, wenn ihre Höhe von der der überhaupt nächsten Station um höchstens 150 m oder nicht mehr als die der anderen abweicht; ist keine Messreihe lang genug, wird die nächste Station genommen. Die Liste der NOAA nennt das erste und letzte Jahr einer Station für irgendeine Messgröße, nicht für jede, sodass eine Station keine Temperaturen haben kann.',
      ],
    },
    {
      id: 'compare-limits',
      title: 'Was nicht geschieht',
      paragraphs: [
        'Kein Wert wird auf Höhe oder Umgebung umgerechnet: Die Orte liegen auf ihren Höhen, und die Seite nennt den Unterschied. Sie fügt die Faustregel an, dass die Luft pro 100 m Höhe etwa 0,65 K kühler ist, als Regel und nicht als Korrektur; bei Inversionen und in Tälern stimmt sie nicht. Die Seite sagt nicht, welcher Ort wärmer oder nasser ist, sie nennt die Zahlen und ihre Grundlage.',
        'Umzüge einer Station und Wechsel der Geräte werden nicht betrachtet, und die Werte sind so, wie der DWD sie veröffentlicht, nicht homogenisiert: Ein Sprung in einer Reihe kann ein Umzug sein. Die Seite ist kein statistischer Test, ob sich Orte unterscheiden.',
      ],
    },
  ],
}
