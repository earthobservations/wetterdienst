import type { CompareMethodTexts } from './types'

export const compareMethod: CompareMethodTexts = {
  title: 'Stationen oder Orte vergleichen',
  summary: 'Der Vergleich stellt die Monatswerte von zwei bis vier Stationen des Deutschen Wetterdienstes (DWD) für die Jahre nebeneinander, in denen alle lückenlose Werte haben, und sagt, was sich außer dem Wetter unterscheidet. Für einen Ort bildet er keinen eigenen Wert und rechnet nichts auf die Höhe um.',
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
        'Ein Ort ist keine Station und hat keine eigenen Messwerte. Wählst du einen Ort, vertritt ihn die nächstgelegene Station innerhalb von {reach} km, die noch Werte liefert und deren Reihe mindestens {min} volle Jahre der gewählten Jahre umfasst; die Seite nennt sie mit ihrer Entfernung und ihrer Höhe. Wurde eine nähere Station übergangen, weil ihre Reihe zu kurz ist, sagt die Seite das und nennt sie; hat keine Station in Reichweite genug Jahre, wird die nächste verwendet und die meisten ihrer Zahlen fehlen, was die Seite sagt. Die Reihe wird an den Temperaturen und den Zahlen der Frost- und Sommertage gemessen: Eine Station mit einer längeren Niederschlagsreihe gilt nicht als eine, die die Jahre hat. Eine Station, die du aus der Liste unter dem Ort wählst oder die ein Link nennt, wird bei einer Änderung der Jahre nie ersetzt. Gibt es für einen Ort in Reichweite keine Station, sagt die Seite das, nennt die nächste und verwendet sie nicht. Du kannst eine andere der Stationen in der Nähe des Ortes wählen. Einer Station kann in den gewählten Jahren eine der sieben Größen fehlen: Ihre Zeile hat dann keine Zahl.',
      ],
    },
    {
      id: 'compare-years',
      title: 'Welche Jahre zählen',
      paragraphs: [
        'Ein Jahr zählt für eine Größe nur, wenn jede verglichene Station für alle zwölf Monate einen Wert hat. Fehlt an einer Station ein Monat, fällt das Jahr für alle weg; so beruhen das Jahr und jeder seiner Monate auf denselben Jahren. Jede Größe wird für sich gezählt: Eine kann weniger Jahre haben als eine andere, und ihre Zeile nennt die Zahl. Die Jahre in der Überschrift sind die meisten, die eine Größe hat. Eine zu zweien hinzugefügte Station kann also nur Jahre wegnehmen: Die Seite sagt dann, wie viele die ersten beiden gemeinsam haben und wie viele mit jeder weiteren Station bleiben.',
        'Das ist strenger als die Regeln der Weltorganisation für Meteorologie für eine Klimanormalperiode, die einige fehlende Werte zulassen. Es ist einfach zu sagen, und die Zahl der Jahre wird gezeigt. Eine lockerere Regel wäre eine eigene Entscheidung.',
      ],
    },
    {
      id: 'compare-figures',
      title: 'Die Zahlen',
      paragraphs: [
        'Die Zahl eines Jahres entsteht aus seinen zwölf Monaten. Bei einer Temperatur ist es der Mittelwert der zwölf Monatsmittel, jeder Monat zählt gleich viel, so bildet der DWD auch seine eigenen Jahreswerte. Bei Niederschlag, Sonnenscheindauer, Frosttagen und Sommertagen ist es die Summe der zwölf Monate. Die Zahl einer Station ist der Mittelwert ihrer Jahreszahlen über die gemeinsamen Jahre, die Zahl eines Monats der Mittelwert dieses Monats über dieselben Jahre.',
        'Bei zwei Seiten ist die Differenz A − B die Zahl von A minus die Zahl von B. Bei drei oder vier ist eine Seite der Bezug, A, sofern du keine andere wählst, und jede andere zeigt ihre Zahl minus die des Bezugs; B − A hat also das umgekehrte Vorzeichen von A − B. Eine Differenz wird aus den Werten vor dem Runden gebildet; sie ist also der Mittelwert der Jahresdifferenzen über die gemeinsamen Jahre. Sie wird nur über Daten gebildet, die alle Stationen haben: Ein fehlender Wert gilt nie als null. Eine Temperaturdifferenz ist eine Zahl in Kelvin.',
      ],
    },
    {
      id: 'compare-few',
      title: 'Wenn es keine Zahl gibt',
      paragraphs: [
        'Eine Zahl braucht mindestens {min} gemeinsame Jahre. Bei weniger zeigt die Tabelle einen Strich und nennt die Zahl der gemeinsamen Jahre: Aus weniger wird keine Zahl gebildet. Standard ist die Klimanormalperiode 1991 bis 2020. Du kannst andere Jahre wählen, mindestens {min} und höchstens {max}; das laufende Jahr ist nie vollständig und zählt nie.',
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
