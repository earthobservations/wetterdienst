Den Explorer fënnt Wiederstatiounen op enger Kaart a liest hir Observatiounen, ouni datt du Code schreifs. Wiel en Ubidder an en Netzwierk, dann eng Opléisung, en Datesaz a Parameteren, a wiel duerno Statiounen op der Kaart aus. E Datebetrachter weist d'Resultat als Tabell an als Diagramm an hält et als CSV, JSON oder GeoJSON zum Eroflueden bereet. Drënner ginn d'Wäerterdetailer fir all Parameter a fir all ausgewielte Statioun d'Unzuel, de Minimum, de Maximum, den Duerchschnëtt an d'Zomm un.

Hien huet dräi Modi. **Statioun** liest d'Miessunge vun de Statiounen, déi du auswiels. **Interpolatioun** schätzt d'Wäerter vun engem Punkt aus de Statiounen ronderëm. **Resümee** hëlt bei all Zäitstempel déi nächst Statioun, déi e Wäert huet.

## Beispill

Zinnwald-Georgenfeld (Statioun 05779) huet de Reen vun der Iwwerschwemmung vum August 2002 gemooss. [Maach säin Deeg-Nidderschlag vum 11. bis 13. August 2002 op](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13): 67,9 mm, 312,0 mm an 26,3 mm.

## Froen

### Wat ass den Ënnerscheed tëscht Interpolatioun a Resümee?

Interpolatioun schätzt d'Wäerter vun engem Punkt aus de Statiounen ronderëm. Resümee hëlt bei all Zäitstempel déi nächst Statioun, déi e Wäert huet. All eenzel gëtt eng Rei fir de Punkt, net eng fir all Statioun. Kuck [Interpolatioun & Resümee](/docs/usage/interpolation).

### Gëtt et eng Limitt fir dat, wat ech liese kann?

Den Explorer hält sech un d'Limitte vun der REST API: Eng Äntwert huet standardméisseg héchstens 500.000 Zeilen, an en CSV-Download streamt bis zu 10.000.000. Ass eng Auswiel méi grouss, fänkt den Explorer mat dem neisten Fënster un, dat passt, a seet dir et; Datumer, déi du aginns, bleiwen erhalen. Kuck [Grouss Auswielen](/docs/web-app/explorer#large-selections).

### Rechent hien Eenheeten ëm?

Hie follegt den Eenheeten, déi du an den [Astellungen](/docs/web-app/search-and-settings#settings-and-units) festleegs.

### Gëtt et Tipps fir d'Benotzung?

Wiessel tëschent de Modi a wiel Statiounen op der Kaart oder gëff e manuellen Uert fir Interpolatioun/Resümee an. Gëff e Datumberäich un, wann néideg (Interpolatioun, Resümee oder Daten mat héijer Opléisung). Héichfrequenz-Opléisungen (1/5/10 Minutten) produzéiere vill Wäerter — limitéier de Datumberäich, fir d'Ufroen verständlech ze halen. Wann du plangs z'exportéieren, kuck d'Gréisst vum Resultat am Datevisualiséierer virun a reduzéier d'Statiounen/Parameteren oder de Beräich wann néideg. Benotz d'Astellungen, fir Eenheetsëmrechnung, d'Form vum Resultat (laang/breet) an d'Interpolatiouns-/Resümee-Optiounen ze steieren. Souwuel Interpolatioun wéi Resümee respektéieren d'Distanz vun no Statiounen an d'Distanze pro Parameter — pass se ënner den Avancéierten Astellungen un fir besser Schätzungen. Fir detailléiert Beispiller an API-Äquivalenter kuck d'Dokumentatioun oder d'REST-API-Säit.
