De Explorer finnt Wedderstationen op een Kaart un liest ehre Beobachten, ahn dat du Code schrievst. Söök di een Anbeder un een Nettwark ut, denn een Oplösung, een Datensatz un Parameter, un söök di denn Stationen op de Kaart ut. Een Datenwieser wiest dat Ergebnis as Tabell un as Diagramm un laadt dat as CSV, JSON oder GeoJSON runner. Dorünner geven de Weertendetails för elkeen Parameter un elkeen utsöchte Station de Tahl, dat Sietst, dat Hööchst, dat Middel un de Summ an.

He hett dree Modi. **Station** liest de Meetweerten vun de Stationen, de du utsöchst. **Interpolatschoon** schätt de Weerten vun een Punkt ut de Stationen rundeumto. **Tosamenfaat** nimmt to elkeen Tietstempel de neegste Station, de een Weert hett.

## Bispill

Zinnwald-Georgenfeld (Station 05779) hett den Regen vun de Floot vun'n August 2002 meten. [Maak den Dag-Nedderslag vun'n 11. bit 13. August 2002 op](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67,9 mm, 312,0 mm un 26,3 mm.

## Fragen

### Wat is de Ünnerscheed twischen Interpolatschoon un Tosamenfaat?

Interpolatschoon schätt de Weerten vun een Punkt ut de Stationen rundeumto. Tosamenfaat nimmt to elkeen Tietstempel de neegste Station, de een Weert hett. Elkeen gifft een Reeg för den Punkt, nich een för elkeen Station. Kiek [Interpolatschoon & Tosamenfaat](/docs/usage/interpolation).

### Gifft dat een Grenz för dat, wat ik lesen kann?

De Explorer höllt sik an de Grenzen vun de REST API: Een Antwoort hett standardmäßig hööchstens 500.000 Reegen, un een CSV-Download streemt bit to 10.000.000. Is een Utwahl gröter, fangt de Explorer mit dat jüngste Finster an, dat passt, un seggt di dat; Daten, de du intippst, blievt beholen. Kiek [Groote Utwahlen](/docs/web-app/explorer#large-selections).

### Reken he Eenheiten üm?

He folgt de Eenheiten, de du in de [Instellungen](/docs/web-app/search-and-settings#settings-and-units) fastleggst.

### Gifft dat Tipps för dat Bruken?

Wessel twüschen de Modi un söök Stationen op de Kaart ut – oder giff een Oort för Interpolatschoon/Tosamenfaat in. Giff bi Bedarf een Tietruum an (Interpolatschoon, Tosamenfaat oder Daten mit hööge Oplösung). Hööge Oplösungen (1/5/10 Minuten) maakt väl Weerten – grenz den Tietruum in, dormit de Afraag överschaubor blifft. Vör den Export: Kiek di de Ergebnisgrött in de Datenansicht an un nimm bi Bedarf Stationen, Parameter oder Tietruum trüch. Över de Instellungen stüürst du Eenheitenümreken, Ergebnisform (lang/breet) un de Optschonen för Interpolatschoon un Tosamenfaat. Interpolatschoon un Tosamenfaat richt sik na de Entfernen vun nahe Stationen un na parameterspezifische Weerten – ünner „Verwiederte Instellungen“ kannst du doran dreihn un kriggst betere Schätten. Utföhrliche Bispelen un de passenden API-Afropen staht in de Dokumentatschoon un op de REST-API-Siet.
