# Terminology

The project's own terms, and the word each locale uses for them. A translation of a new string
uses the word in this table wherever the English text says the term, so the same thing is not
called two things on two pages of one language.

The table is read back by `tests/unit/i18n-quality.test.ts`: a cell that differs from the catalog
fails, so it can only say what the catalogs say. The same test checks, for station, parameter,
dataset, resolution, provider, network and period, and for the API page's endpoint (which is not in the
table), that each locale's text contains its word wherever the English text has the term. To change a word, change it in the catalog, here and in the stem
table at the bottom of that test, in one commit.

## The terms

Each cell is the label the app shows for the term, from the key in the second row (`glossary:` keys
are in `glossary/<locale>.ts`).

| Locale | Station | Parameter | Dataset | Resolution | Period | Provider | Network | Date range | Weather service | Settings | Legal notice |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Source key | `stripes.station` | `dataViewer.statParameter` | `parameterSelection.datasetLabel` | `parameterSelection.resolutionLabel` | `history.periods` | `parameterSelection.providerLabel` | `parameterSelection.networkLabel` | `dateRange.label` | `home.dataProvidersTitle` | `common.settings` | `footer.legal` |
| `en` | Station | Parameter | Dataset | Resolution | Periods | Provider | Network | Date Range | Weather services | Settings | Legal notice |
| `de` | Station | Parameter | Datensatz | Auflösung | Zeiträume | Anbieter | Netzwerk | Zeitraum | Wetterdienste | Einstellungen | Impressum |
| `de-hh` | Station | Parameter | Datensatz | Oplösung | Tietrüüm | Anbeder | Nettwark | Tietruum | Wedderdeenste | Instellungen | Impressum |
| `fr` | Station | Paramètre | Jeu de données | Résolution | Périodes | Fournisseur | Réseau | Plage de dates | Services météorologiques | Réglages | Mentions légales |
| `es` | Estación | Parámetro | Conjunto de datos | Resolución | Periodos | Proveedor | Red | Rango de fechas | Servicios meteorológicos | Ajustes | Aviso legal |
| `it` | Stazione | Parametro | Dataset | Risoluzione | Periodi | Fornitore | Rete | Intervallo di date | Servizi meteorologici | Impostazioni | Note legali |
| `nl` | Station | Parameter | Dataset | Resolutie | Perioden | Aanbieder | Netwerk | Datumbereik | Weerdiensten | Instellingen | Juridische informatie |
| `pl` | Stacja | Parametr | Zbiór danych | Rozdzielczość | Okresy | Dostawca | Sieć | Zakres dat | Służby meteorologiczne | Ustawienia | Nota prawna |
| `cs` | Stanice | Parametr | Datová sada | Rozlišení | Období | Poskytovatel | Síť | Rozsah dat | Meteorologické služby | Nastavení | Právní informace |
| `da` | Station | Parameter | Datasæt | Opløsning | Perioder | Udbyder | Netværk | Datointerval | Vejrtjenester | Indstillinger | Juridisk meddelelse |
| `lb` | Statioun | Parameter | Datesaz | Opléisung | Perioden | Ubidder | Netzwierk | Datumberäich | Wiederdéngschter | Astellungen | Impressum |

## Terms that are different things

- **Settings** (what the user switches in the app: units, names, an interpolation's distances) and
  **parameters** (what is measured) are two words in every locale. French used `Paramètres` for
  both until GH-2610; settings are `Réglages` now (`Réglages avancés`, `Réglages du graphique`,
  `tes réglages de l'application`) and `Paramètres` stays the measured quantity. In the browser's
  own words (`fr` `location.denied`: "les paramètres du site") the browser's name is kept.
- The **legal notice** is `Impressum` in `de`, `de-hh` and `lb` (the German name of the page),
  `Mentions légales`, `Aviso legal`, `Note legali`, `Nota prawna`, `Právní informace` and `Juridisk
  meddelelse` elsewhere; `nl` is `Juridische informatie`, not `Colofon`, which is the imprint a
  publisher prints in a book.
- **Period** is a stretch of time in a station's history (the periods of missing data), and **date
  range** is what the user picks in the date picker. Both are "Zeitraum" in German and `Tietruum` in
  `de-hh` (the period's plural is `Tietrüüm`), where the two collapse; every other locale has two
  words.
- **Resolution** is the interval a value stands for (10 minutes, daily), never the date range.
- **Provider** is the source of the data (DWD, NOAA) and **weather service** is the institution
  behind it: the home page counts weather services, the explorer picks a provider. The
  **operator** of a station, from the station history, is a third thing and is not translated as
  provider (`Betreiber`, `exploitant`, `gestore`, `operator`, `Bedreiwer`, `provozovatel`, ...).
- **Quality flag** is the word each locale settled on for a flag, as in `precipitation_type_flags`;
  `i18n-parity.test.ts` holds a locale to it (Kennung, flag, vlag, indicateur, ...). The quality marks of
  the sources (`quality`, `quality_wind`, ...) are no parameters, are not in `/api/glossary` and have no label.

## Address and spelling

Every locale speaks to the reader in the **informal singular**, as one person talks to another, and
not in the polite form, which sounds like an office. The app is a free tool made by a person for people
(see the "values" on the about page), and one register in every language means a text read in a second
language does not change tone. A new string follows this; a translation that slips back into the polite
form is a defect (GH-3157).

| Locale | Address | Quotation marks | Spelling and notes |
| --- | --- | --- | --- |
| `en` | you, your | “…” | British spelling (`humanised`, `colour`), as `en-GB` in `nuxt.config.ts`; English has no other form to choose |
| `de` | du, dein, dir | „…“ | `Wähle`, `Tippe`, `Öffne` (singular imperative, no `Sie`) |
| `de-hh` | du | „…“ | Plattdüütsch (Low German, Hamburg), in the UI text and in the glossary alike |
| `fr` | tu, ton/ta/tes, te | « … » | a no-break space before `: ; ? !` and inside the guillemets; `Choisis`, `Touche`, `Que souhaites-tu` (a verb of the first group has no `-s` in the imperative except before `y`/`en`) |
| `es` | tú | «…» | `periodo`, not `período` |
| `it` | tu | «…» | |
| `nl` | je | “…” | |
| `pl` | imperative, second person singular | „…” | |
| `cs` | ty (singular: `chceš`, `tvůj`/`tvoje`) | „…“ | the singular imperative has no `-te` (`Vyber`, `Zkus`), a text that names no one and needs no gender is preferred over `-l`/`-la` (`Našla se chyba?`, as `Našel jsi` would be masculine) |
| `da` | du | “…” | |
| `lb` | du, dir, deng/däin | „…“ | the plural `Dir`/`Är` the catalog used before GH-3157 is gone; the singular imperative is the stem (`Wiel`, `Kuck`, `Ruff … of`, `Gëff … an`) |

The apostrophe is the straight `'` in every locale, and `«…»` in the legal page's operator note is the
marker of a field to fill in, not a quotation. `tests/unit/i18n-quality.test.ts` holds the catalogs to
the quotation marks and the apostrophe, to the French spacing, and to the informal address: it looks for
the formal pronouns and possessives of every locale that has them (`Sie`/`Ihr…`/`Ihnen`,
`vous`/`votre`/`vos`, `vy`/`vás`/`váš…`, `Dir`/`Är…`, `usted`, `Lei`, `u`/`uw`, `Pan`/`Pani`, `Dem`/`Deres`)
and for the formal imperative of de, fr, cs and lb (`-ez`, `-te`, a list of Luxembourgish plural
imperatives). A place where such a word is right (a plural "you" that addresses several people, a thing
that only looks like one) is listed in that test with its reason. What it cannot find is a verb form
without such a marker (Spanish `obtiene` for `obtienes`, an `lb` plural imperative that is also a
third-person form), so a new text is read through once as a whole.

## Luxembourgish n-rule

`lb` writes the Eifeler Regel as *D'Lëtzebuerger Orthografie* (ZLS, chapter 6, "D'n-Reegel") has it
(GH-4736): the final `n` or `nn` of an unstressed ending, an article, a pronoun, a preposition or an
auxiliary is not written before a consonant (`de Ball`, `Statioune vum`, `gi mer`, `wa keng`),
except before `d h n t z`, and stays before a vowel and before a pause (a comma, a colon, a
parenthesis, the end of the text; `Statiounen:`, `Statiounen, déi`). What follows from it here:

- `ginn`, `sinn`, `wann`, `dann`, `kann`, `hunn` are `gi`, `si`, `wa`, `da`, `ka`, `hu` before a
  consonant and stay before a vowel (`Statioune gi gelueden …` against `Statioune sinn ëmmer
  gruppéiert` and `ginn an dengem Browser gespäichert`); the `-nn` of a noun or adjective stays
  (`Enn`, `ronn`).
- A noun or adjective on an unstressed `-en` follows the rule (`Daten` becomes `Date`, `Balken`
  `Balke`, `dréchen` `dréche`, `oppen` `oppe`, `neisten` `neiste`); a noun with a stem `n` after a
  stressed vowel keeps it (`Statioun`, `Positioun`, `Versioun`, `Homogen`, `Heterogen`), and so do
  the monosyllabic nouns on `-een` (`Reen`, where the official text leaves it optional).
- `un`, `an`, `vun` are `u`, `a`, `vu` before a consonant (`a féier se aus`, `vu wetterdienst`).
- Before `si`, `se`, `sech`, `säin`, `seng`, `sou` the `n` is optional and is left as written.
- A hyphenated compound follows the word after the hyphen for the `n` inside it (`24-Stonnen-Duerchschnëtt`,
  `Minutte-Wäerter`, `Statiounen-Historique`); the word before it is read by the compound's first sound (below).
- The first sound is the spoken one: numbers by their spoken form (`vu 5 Minutten`, `a 24 h`:
  `véieranzwanzeg`), abbreviations by the first letter's name (`en CSV`, `an MCP`).
- A placeholder keeps the `n` (`vun {total}`, `den {day}`), because its value is not known. Two
  are read by what they show: `{unit}` as a consonant (`a {unit}`: `mm`, `°C`, `m/s`, `%`, and the sunshine `h`, spoken
  `Stonnen`; the snow depth is the exception, `an {unit}`, written for its default `cm`, spoken
  `Zentimeter`, and wrong for a user who sets `mm`), `×2` as `mol zwee` (`a ×2`), and a
  slot that always shows one fixed string by that string (`a {parametersParam}`: `parameters`).
- A word that is German and not Luxembourgish is not touched by the n-rule; it is replaced, see
  below (`Zeilen` is `Reien`, `Sorte` `Zort`, `alle Arten` `all Aarten`; `Quelle` for the plural was an n-rule slip, `d'Quellen hannert`), or listed in
  the tables further down as a word to replace.

## Luxembourgish endings and genders

Found in the review of the n-rule pass (GH-4744). The authority is the LOD (Lëtzebuerger Online
Dictionnaire, lod.lu): its declension tables for the adjectives, its gender for the nouns. No native
reader (decision 2026-12-11), so a word the LOD does not list is named below with the gender the
catalog already gave it.

**Adjectives and participles.** One declension, with or without an article; the written `-en` then
follows the n-rule (`-e` before a consonant but `d h n t z`, `-en` before a vowel, `d h n t z` and a
pause).

| | singular | plural |
| --- | --- | --- |
| masculine, all cases | `-en`: `de leschten Hierscht`, `en neie Modelllaaf`, `Éischten Heeschnëtt` | |
| feminine, nominative and accusative | none: `déi nootst Statioun`, `eng net erlaabt Operatioun` | |
| feminine, dative | `-er`: `vun der nootster Statioun` | |
| neuter, nominative and accusative | `-t` where the stem allows it (`e wäisst Gebai`), none after a stem on `t` (`dat éischt Wuert`) | |
| neuter, dative | `-en`: `an engem eenzege Format` | |
| nominative and accusative | | none: `déi ausgewielt Statiounen`, `Geschat Wäerter` |
| dative | | `-en`: `bei den ausgewielte Parameteren` |

- The dative of the masculine and the neuter is `-en`, not the German `-em` (the LOD gives `neien`,
  `kalen`, `schwéieren`): `vun > {amount} neie Schnéi`, `viru schwéiere Wieder`, `aus signifikante
  Wieder`, `vu vergaangene Reen`.
- A weak participle has no ending where a feminine or a plural has none (`ausgewielt`, `gewielt`,
  `gefrot`, `geschat`, `genannt`, `erlaabt`); a strong one is its `-en` form with the n-rule
  (`Gewise Statiounen`, from `gewisen`).
- `eegen` has its stem `n`: `keng eegen Héicht`, `seng eegen Datei`, but `keng eege Prognos`.
- A hyphenated compound is read by its first sound, a number by its spoken form: `Stäerksten
  Ee-Meil-Wandstouss`, `Stäerksten 1-Minutt-Wandstouss` (`ee`), `Stäerksten 2-Minutte-Wandstouss`
  (`zwou`), but `Stäerkste 5-Sekonne-Wandstouss` (`fënnef`).

**Genders** (LOD unless noted). Feminine: `Fënster` (and so `Zäitfënster`; plural `Fënsteren`,
`Fënstere`), `Rei` (plural `Reien`, `Reie`; a row of a table or a list, which replaces the German
`Zeile`; `Zeil` is the LOD's word for a line of text and stays there, `d'Zeil ënner dem Diagramm`),
`Quell`, `Zort`, `Aart`, `Héicht`, `Schnéihéicht`, `Déift`, `Datei`, `Schauer`, `Schleif`, `Zell`,
`Sich`, `Ufro`, `Äntwert`, `Offer`, `Sträif`, `Plaz`. Masculine: `Defizit` (`Mëttlere Sättigungsdefizit`), `Historique`, `Zougang`, `Diagramm` (`den Diagramm`), `Projet` (`de Projet`), `Logo`, `Menü`, `Tool` (so `Iwwer dësen Tool`), `Resümee` (`den deegleche
Klimaresümee`), `Observatoire`, `Programm`, `Schnëtt` (`Heeschnëtt`), `Fall` (`Nolfall`,
`Blatfall`), `Drock` (`Dampdrock`, `Loftdrock`), `Stand` (`Waasserstand`), `Niwwel`, `Damp`,
`Hierscht`, `Wanter`, `Summer`, `Schnéi`, `Wandstouss`, `Feeler`, `Rechteck`. Neuter: `Netzwierk`
(`hiert Netzwierk`), `Gebai`, `Fréijoer`, `Joer`, `Enn`, `Wuert`, `Bild`, `Wierk`, `Instrument`.
Not in the LOD, so the gender the catalog already had: `Ofloss` and `Scan` (masculine, as the German
`Abfluss` and `Scan`), `Schnëttstell` (feminine, as `Stell`), `Modelllaaf` (masculine).

The LOD also settles that some words the earlier review took for German are Luxembourgish: `Warnung`
(plural `Warnungen`, `Warnunge`), `Korrektur` (`Korrekturen`, `Korrekture`), `Aufgab` (`Aufgaben`,
`Aufgabe`: `Allgemeng Aufgabe wéi`), `Gewässer`, the compass points, `verfügbar` (one form is kept,
`disponibel`, which the catalog already used), `wiesselhaft`.

## Luxembourgish vocabulary

The German leftovers that #4745 and #4749 left (GH-4751), replaced by the LOD's word (lod.lu, reached
by its API, searched in Luxembourgish and by the German, English and French meaning). No native reader
(decision 2026-12-11): a word the LOD lacks is a compound of LOD words or a loanword, named
below; where the maintainer chose otherwise, the bullet says so (Visibility).
The n-rule and the endings above apply to every new text (`Riefstack, fréi zeideg`, `Rout Kréischel`
with no ending on the feminine, `Schwaarzen Hielenner` with the masculine `-en`, `leemege Sand`
by the n-rule).

- **Dew point:** `Dapunkt` (LOD `Da`, masculine, "dew", and `Punkt`), in the glossary, in the
  meteogram, in `forecast.lb.md`; the earlier `Daupunkt` of the UI is not Luxembourgish either.
- **Cloud cover:** `Wollekebedeckung` (LOD `Wollek`, with its n-rule form `Wolleke`, and `Bedeckung`,
  feminine: coined, the LOD has the noun only inside `Mond-Nues-Bedeckung`, and the adjective
  `bedeckt`, "overcast"), for `Bewölkung` and `Bewölkungsgrad` alike (`en` has "cloud cover" for both, "Cloudiness" for the dataset `cloudiness`);
  `Gesamtwollekebedeckung` (LOD `gesamt`) for the total in the glossary. In the meteogram's readout
  and table the total is `Total Wolleken` (LOD `total`, the adjective, uninflected in the plural like `Héich`), as the neighbours are `Héich`, `Mëttel` and
  `Niddreg Wolleken`: `Gesamtwollekebedeckung` was wider than the readout's column at 320 px.
  `Mëttler`, `Effektiv` and `mëttlerer` are the feminine forms of the table above.
- **Gust:** `Wandstouss` (LOD), for `Bö` and `Wandbö`.
- **Silt and loam:** `Silt` (not in the LOD: the loanword of `en` and `nl`; `Schluff` is German) and
  `leemeg` (LOD, "clayey", `Leem` is "loam"): `leemege Silt`, `leemege Sand` (masculine `-en`, no `n`
  before `S`).
- **Frozen ground layer:** `Fraschtschicht` (LOD `Frascht`, masculine, "frost", and `Schicht`,
  feminine) and `Fraschtschichtdéckt` (LOD `Déckt`, feminine, "thickness"; there is no noun `Dicht`,
  so `Äisdéckt` and `Waasserfilmdéckt` of the two other thickness labels follow).
  The same word is in `Fraschtdeeg` (`count_days_frost`) and `Fraschtdag` (`ask.day.temperature.frost`,
  `ask.day.class.frost`), compounds the LOD does not list, as `Fraschtschicht`.
- **Sunshine duration:** `Sonnendauer` (LOD `Sonn`, "sun, sunshine", and `Dauer`), as the seven other
  labels of the glossary already had it, for the parameter and for the measurement topic. The dataset `sun` is
  `Sonneschäin` as the three probability labels have it (`Schäin` is the LOD's "light", `Sonnebrand`
  has the linking `-e`), not `Sonnenschäin`.
- **Previous image:** `Viregt Bild` (LOD `viregt`, "previous"; neuter nominative, no ending after
  the stem `t`); `Virescht` means "at first".
- **The same:** `déi selwecht`, `dee selwechte`, `dat selwecht`, in two words as the LOD writes it
  (`dee selwechte Problem`, `dat selwecht`), with the endings of the table above.
- **Phenology reporters:** the dataset names `annual_*` and `immediate_*` say who reports
  (`Jahresmelder`, `Sofortmelder`; `en` "Annual reporters", "Immediate reporters"). The LOD has no
  word for such a reporter (`Rapporter` is the one of a law, `Meldung` a message); the volunteers
  are observers, so `Järlech Observateuren` (LOD `Observateur`, glossed only "amtlicher Beobachter",
  and `järlech`) and `Direkt Observateuren` (`direkt`), the plural with no ending after the adjective and the `n` kept before
  the colon. The "ripening" of the early and late varieties is `zeideg` (LOD, "ripe", of fruit
  and grain): `fréi zeideg`, `spéit zeideg`, `mëttelspéit zeideg` (`mëttelspéit` coined from the LOD's `mëttel` and `spéit`).
- **Plants** (LOD words, or compounds of LOD words with the parts named; the German word given for it): `Rommel` Rübe, `Fudderrommel` Futterrübe
  (`Fudder`) and `Zockerrommel` Zuckerrübe (`Zocker`), `Mais`, `Huewer` Hafer, `Geescht` Gerste
  (`Summergeescht`, `Wantergeescht`), `Wanterkar` Winterroggen (`Kar`), `Wanterraps` (`Raps`),
  `Wäisse Kabes` Weißkohl (a secondary headword of `Kabes`), `Dauerwiss` Dauergrünland (`Dauer` and `Wiss`, "meadow"), `Feldaarbecht`
  Feldarbeit (`Feld`, `Aarbecht`: coined), `Weedgang` Weidegang (`Weed`, "pasture", and `Gang`: coined), `Bier` Birne (the catalog's
  `Bir` is not the LOD's spelling), `Promm` Pflaume (the catalog's `Plomm` is the LOD's "feather down"), `Kréischel` Johannisbeere (`Kréischel (all Zorten)`: the LOD's first meaning is the generic term of the currants and the gooseberry, the gooseberry has its own dataset; the LOD gives it for the currant, the
  red currant and the gooseberry: `Rout Kréischel`, and `Déck Kréischel` for the gooseberry, the secondary headword of the LOD's meaning 3),
  `Sauerkiischt` and `Séisskiischt` (`Kiischt`, `sauer`, `séiss`), `Drauwekiischt` Traubenkirsche
  (`Drauf`, plural `Drauwen`; `blo Drauwen` blaue Trauben), `Rivaner` for `Müller-Thurgau` (the LOD
  names both), `Hierschtblumm` Herbstzeitlose, `Schwaarz Eller` Schwarz-Erle (`Eller`, feminine,
  "Erle", also `Eller (all Aarten)`), `Schwaarzen Hielenner` (a lemma of the LOD), `Schléiwendar`
  Schlehe, `Ieselsfouss` Huflattich, `Hieselter` Hasel (the shrub: the LOD's `Hasel` has no plant sense, the fish is `Hasselter`),
  `Erika` Heidekraut, `Schnéigläckelchen`, `Bäifouss` Beifuß, `Pissblumm` Löwenzahn, `Spackelter`
  Hunds-Rose, `Bich` Rotbuche, `Bëschweid` Sal-Weide (LOD "saule marsault"), `Käschtebam` Rosskastanie
  (the LOD glosses it "Edelkastanie, Rosskastanie"), `Summerlann` Sommer-Linde and `Wanterlann`
  Winter-Linde (`Wanterlann` is the LOD's), `Neelchesbam` Flieder, `Plän` Spitz-Ahorn (LOD "érable
  plane"), `Fiicht` Fichte, `Dänn` Tanne (the LOD gives it for the spruce too, `Fiicht` is the spruce only), `Summereech` Stiel-Eiche (LOD "chêne pédonculé"), `Kifer`
  Kiefer, `Bierk` Birke (also for the Hänge-Birke: the LOD has no species), `Bëschanemon`
  Busch-Windröschen, `Wiss-Fuusseschwanz` Wiesen-Fuchsschwanz (`Fuusseschwanz`
  is the LOD's "fox tail", the grass has no entry), `Wiss-Knujelgras` Wiesen-Knäuelgras (`Knujel`
  is the LOD's `Knäuel`), `Wäissdar mat zwee Griffelen` Zweigriffliger Weißdorn (`Griffel` is the
  LOD's, not as a botanical term), `Europäesch Lärch`.
- **Not in the LOD, kept as loanwords or in the catalog's spelling:** `Robinie`, `Forsythie`,
  `Lärch` (as `Esch` and `Bierk`, the German word without its `-e`), `Eberesch` (the LOD's `Ielenter`
  is the Elsbeere and the Mehlbeere, not the Eberesche, Sorbus aucuparia), `Esch` for the ash tree (the
  LOD has only the place name; the pollen label already said `Esch`), `Kornelkiischt` (`Kiischt` and
  the German `Kornel-`). `Riefstack` is the LOD's word for Weinstock (`Rebstock, Weinstock`) and
  replaces the catalog's `Wäistack` in the grapevine labels and in `phenology_bleeding_first`.
- **Harvest:** `Recolte` (LOD, feminine, "Ernte"), for `Ernte` in every phase label: `Recolte mat der
  Hand`, `Kärerecolte, Ufank` (`Kär`, masculine, the grain, plural `Kären`, n-rule form `Käre`
  before the `r` as in `Wolleke-`), `Silo-Recolte, Ufank` (`Silo` is the LOD's silo and silage, so
  the cuts are `Siloschnëtt`, not `Silageschnëtt`: the LOD has no `Silage`). The grape harvest is
  `Drauwelies` (LOD, "Traubenlese"; `Wäileies` is not in it).
- **Ripe:** one word for the phenology page, the LOD's `zeideg` ("ripe", of fruit and grain), in
  the datasets (above), in `Drauwe pléckzeideg`, `Éischt zeideg Friichten` and, as a noun, in
  `Zeidegkeet` (`Mëllechzeidegkeet`, `Deegzeidegkeet`, `Giel Zeidegkeet`, `Vollzeidegkeet`,
  `Pléckzeidegkeet`; `Deeg` is the dough, `Teig`, here, and the plural of `Dag` elsewhere) and
  `Zeidegung` ("ripening", from the LOD's verb `zeidegen`). The LOD has neither noun; `Rei` of
  the earlier labels (`Mëllechrei`, `Plécksrei`) is the LOD's "row", not a ripeness, and `reif`
  and `Reifung` are German.
- **Sprouting and shooting** (GH-4758, GH-4759): the LOD has no noun for the act of sprouting (it has
  no `Austrieb` either), so the label is the verb as a noun, as `Planzen` is for `planzen`.
  `ausschéissen` is the LOD's "austreiben [sprießen]" (botany) and `schéissen` has the same
  meaning: `Ausschéissen, Ufank` (sprouting) and `Schéissen, Ufank` (shooting, of the stem). The
  LOD gives both verbs the one meaning, so the two phases are told apart by the prefix, as the
  German `Austrieb` and `Schossen` are: the shoot coming out of the bud (`aus-`) and the stem
  shooting up. The shoot itself is `Schoss` (LOD, masculine, "Spross, Trieb", also the shot):
  `Meeschoss` (`Mee` is May) and `Gehaansschoss` (`Gehaansdag` is the Johannistag, `Gehaanskraut`
  the St John's wort). The German `-schieben` of the heading, the silk, the tassel and the panicle
  (`Äerenschéiwen`, `Narbefiedemschéiwen`, `Fändelschéiwen`, `Rispeschéiwen`) has no LOD verb
  (`schéiwen` is not in it; `drécken` is "schieben, drücken"), so it is `schéissen` too:
  `Éieschéissen` (`Éi` is the LOD's feminine "Ähre", plural `Éien`, n-rule form `Éie`; the earlier
  `Äer-` is not in it), `Narbefiedemschéissen` (`Narb`, plural `Narben`, n-rule form `Narbe`, is the
  LOD's scar; the stigma of a flower is the same word in German; and the plural `Fiedem` of
  `Fuedem`, "Faden"), `Fändelschéissen` (`Fändel` is the LOD's flag, the German `Fahne` of the
  maize tassel) and `Rispeschéissen` (the panicle, `Risp` as `Lärch` and `Esch` write the German
  word without its `-e`, is not in the LOD; `Rispe-` is its compound form).
- **Sowing, planting, emergence:** the sowing is `Sot` (LOD, feminine, meaning 2 "Saat, Saatzeit",
  "sowing"; meaning 1 of `Sot` is the seed; `séien` is the verb, and `Séien` is also the plural of
  `Séi`, the lakes), not `Aussoen`, which is the plural of `Ausso` ("Aussage") and the LOD's
  `aussoen` "aussagen, ausdrücken"; `Planzen` (the verb as a noun) stays. The emergence of the seedlings (German `Auflaufen`, which the LOD does not
  list) is `Opkommen` (LOD `opkommen`, "aufkommen [entstehen, sich bilden]", "to come up");
  `oplafen` is "aufquellen" of tissue and `opgoen` "aufgehen" in the sense of a sun, a door or
  dough.
- **Growth:** `Längewuesstem` (LOD `Wuesstem`, masculine, which the LOD gives as the variant of
  `Wuesstum`, "Wachstum [Zuwachs]", the form that carries the gloss; `Länge` is the form of `Längt`
  in compounds, as in the LOD's `Längegrad`), not `Längewuestem`; `Knospeschwëllen` (the LOD verb
  `schwëllen`, which it glosses for a part of the body, is the cognate of the German `schwellen`;
  the LOD's other swelling verbs, `uschwëllen` of a body part, `quëllen` by soaking and `oplafen`
  of tissue, are no closer; `Knosp`, feminine, "Knospe", has the n-rule form `Knospe`), not
  `Knospeschwellen`, whose `Schwellen` is the plural of `Schwell` (sleeper, threshold); the
  bleeding of the vine is `Éischt Bludde vum Riefstack` (LOD `bludden`, "bluten", the noun is the
  infinitive and takes the n-rule), not `Blude`.
- **Leaf and needle:** `Blat` (LOD, neuter, plural `Blieder`; the LOD's `Blatlaus` and the catalog's
  `Blatfiichtegkeetsdauer` have it as the stem) in every compound, not `Blaar-`: `Blatentfaltung`,
  `Blatbildung`, `Blatverfierwung`, `Blatfall`. `Entfaltung` is coined from the LOD's `entfalen`
  ("sich entfalten") as `Verfierwung` (LOD) is from `verfierwen`, and `-bildung` (`Blatbildung`,
  `Knospebildung`, `Rosettebildung`) from `bilden` ("sich bilden [entstehen]"), since the LOD's
  `Bildung` is only "education".
- **Autumn:** the LOD has `Hierscht` and `summerlech` and `wanterlech`, no `hierschtlech`, so the
  autumn phases say where, as the German `herbstliche` does not carry over: `Blatverfierwung am
  Hierscht`, `Blatfall am Hierscht`, `Nolverfierwung am Hierscht`, `Nolfall am Hierscht`.
- **Green and observation area:** the German `werden` of `Gréngwerden` is the LOD's `ginn` ("werden
  [sich entwickeln zu]"): `Gréng ginn, Ufank` (the `n` stays before the comma; the LOD's `gréngen`
  is "greinen", to whimper). The LOD lists `Gebitt` but no noun for watching something, only the
  verbs `observéieren` and `beobachten`: `Bléi Enn am observéierte Gebitt` ("in the observed
  area"). The rest of the catalogue writes `Observatioun` (`DWD-Observatioun`,
  `Observatiounsdaten`), which the LOD does not list either; `Bléi Enn am Observatiounsgebitt` is
  the alternative that matches it.
- **Kept, with the reason:** `Bestand zou` (the LOD's `Bestand` is "Bestand [Anzahl]", the stock of
  fish or books; the plants standing in a field are the same word in German and Luxembourgish, and
  `zou` is the LOD's "zu, geschlossen") and `Rosettebildung` (the LOD's `Rosett` is the ornament and the
  anus; the leaf rosette of a plant is the same word in German, French and English, and the LOD has no
  other).
- **Visibility:** `Siichtwäit` (feminine, as `Siicht`; coined from the LOD's `Siicht`, "view", and
  `wäit`, which the LOD has as an adjective only; chosen by the maintainer over the LOD's own
  `Visibilitéit`, "Sicht, Sichtweite"), in the glossary and in `measurement.topics.visibility`,
  with `Mëttler Siichtwäit` and `Siichtwäitklass`; the German `Sichtwäit` is gone.
- **Evaporation:** `Verdonstung`, the noun of the LOD's verb `verdonsten` ("verdunsten", "to
  evaporate"; the LOD has no noun, nor `Verdampung` or `Evaporatioun`, only the verbs
  `verdämpen` and `evaporéieren`), in the glossary and in `measurement.topics.evaporation`, which
  had `Verdonschtung`, which writes the `s` of `verdonsten` as `sch`.
- **Pollen labels** (the glossary's `pollen_load_*` and the `uvPollen` panel) that named the same
  plants in other words follow the LOD: `Hieselter` (was `Hasel`), `Eller` (`Ierle`), `Kar`
  (`Roggen`), `Bäifouss` (`Béifouss`).

## Counts

A message that says how many of something is written in plural forms separated by `|`: two (`{count}
value | {count} values`) in every locale but `pl` and `cs`, which have three (one, few, other:
`{count} wartość | {count} wartości | {count} wartości`). `i18n/plural-rules.ts` says which form a
count takes, from the CLDR rules of the language (French takes the first for 0 and 1, the others for
1 only). vue-i18n takes the form from the named `{count}`, so the number the noun follows is the one
called `count`: `t('dataViewer.valuesCount', { count })`, and `glossary.count` is "{shown} of
{count} parameters", the total being the `count`. `tests/unit/i18n-quality.test.ts` holds every
locale to the number of forms and to `{count}` in each of them. A count that needs no form
("Estimated values: {count}") is not written in forms.

## Numbers, dates and coordinates

A number the app shows is written in the language of the page: `formatNumber` for text, and `valueFormat`/`tickFormat` (`utils/explorer-option.ts`) for the Explorer chart's readout and axes. The day and month
of the Meteogram's day cards come from the language's tag (`en-GB`, `de-DE`, as `nuxt.config.ts` has
them), as the bare `en` is American. The moment of a forecast run (the Meteogram's run list) is
written by `formatRunTime`, in the language's order ("15.10.2026, 04:00 UTC", "15/10/2026,
04:00 UTC"). The timestamps of a table of data (the history's dates, the data viewer's
`timestamp` column) stay ISO 8601 as the API gives them, since a reader copies them. A label that
is followed by its value takes the colon from `common.colon`, which French sets with a no-break
space before it (`tests/unit/i18n-source.test.ts` holds the source to it, as to a date written out
of its parts and an `Intl` call that names no language). Coordinates and elevations are the
exception to the rule for numbers and keep a point in every language (`toFixed`): a position is
copied into a map or a query, and the number input that takes one reads a point.

Every `Intl`, `toLocale*String` and luxon `setLocale` call is handed the language that
`useFormatLanguage()` answers (named `formatLanguage`), never the app's code (`lb`, `de-hh`) or a
tag read from `localeProperties`: it is the locale's tag (`en-GB`, `de-DE`) through `withData`.
Chrome has no data for Luxembourgish and writes `lb` in the system's language (an English reader
gets `en-US`: numbers "1,234.5", dates month first), so `withData` asks for German (`de-LU`) in
its place, whose order and separators Luxembourgish shares. `de-hh` is written as `de-DE`. The
helpers of `utils/format.ts` take a code or a tag and map it themselves. A time of day is written
by `formatHour` (the Meteogram's axis: "04:00" in German, "04.00" in Danish), in the station's
zone, never built from its parts (`HH:mm`); `tests/unit/i18n-source.test.ts` holds the source to
both.

## Parameter glossaries

The labels of the parameters, resolutions and datasets (`glossary/<locale>.ts`) are held by
`tests/unit/glossary-translations.test.ts` to more than being there and being translated:

- an English label that names a "Maximum", "Minimum" or "Mean" (also "Highest", "Greatest",
  "Strongest"), wherever in the label, is translated with the locale's word for it; the stems are in
  the test and a new locale adds its own;
- one English label has one translation;
- an hour after a number is `h` (`u` in nl, `t` in da), with the English number;
- a soil temperature of a cover or a texture has the word for the soil, and in fr, es and it it opens
  with the words of the plain soil temperature, so that "Maximum soil temperature, grass" is not
  "Maximum temperature, grass" (the other languages put an adjective before the noun, and a
  correct label of theirs has no fixed opening);
- French sets a no-break space before a colon, as the catalog does.

There is no list of exceptions: a label that is right and breaks one of these changes the rule.

## Review status: not natively reviewed

The text of four locales was written without a native speaker, and none has read it since. It is
meant to be understood, not to be the last word, and **a review by a native speaker is welcome**
(an issue or a pull request against the catalog is all it takes):

- `pl` and `cs`: the whole catalogs and, since GH-2968, the three plural forms of the counts; since
  GH-2971 the fallbacks `common.requestFailed` and `common.backendError*`.
- the text of the limit notice and of the note under the date range (GH-3457: `dataViewer.limit*` and
  `dateRange.defaultNote`, `dateRange.clear`) in `pl`, `cs`, `lb` and `de-hh`; the unit plurals of `pl` and `cs`
  (`dataViewer.limitUnit.*`, `limitStationsCount`, `limitParametersCount`) are the ones to look at first, and in
  `pl` the "Aktualny wybór:" of the selection's counts, which stands where English says "You have selected" to
  avoid a case; `de-hh` is German-looking where the Low German could not be told (`Reegen`, `Antwoort`, `Tietruum`).
- `lb` (Luxembourgish): the whole catalog; the explorer mode descriptions, the SQL panel (`query.*`)
  and `history.colMethod` were English until GH-2970, and the fallbacks `common.requestFailed` and
  `common.backendError*` until GH-2971; they are the newest text. The dataset is a
  `Datesaz` (plural `Datesätz`) and a method a `Methode`: the two words that looked borrowed, chosen
  rather than confirmed.
- `de-hh` (Plattdüütsch): the UI text, written for GH-2969 in the language the glossary is in and with
  its vocabulary (`Nedderslag`, `Daag`, `Stünn`, `Weer`/`Wedder`, `lest`, `vun`, `för`, `ünner`). The
  glossary has several spellings of the same word (`Sünnschien`, `Sünnenschien`), so there is no one
  orthography to follow; the UI text leans on the Sass spelling and is itself not uniform. Six words
  are fixed (decided 2026-11-23, GH-2610; table under "Decided" below): snow `Snee`, fresh snow
  `Niesnee`, snow depth `Sneehööchde`, a height in a compound `-hööchde`, a degree in a compound
  `graad` (`-graaddaag`, `-graadstünn`) and humidity `Füchtigkeit`. The fallbacks of GH-2971 (`Afraag is scheefgahn`, `Backend-Fehler`) are
  new text in it. Its word for a flag is `Göödkennen`.
  `Datensatz` is kept as Low German shares the word; `Anbeder`, `Nettwark`, `Oplösung` and `Tietruum`
  are the words chosen for provider, network, resolution and date range.

- The informal address of GH-3157, in **all four locales it changed** (`de`, `fr`, `cs`, `lb`): each
  line that spoke to the reader was rewritten by hand and read through, not by a native speaker. Least
  certain: `cs` `support.reportText` (`Našla se chyba?`, chosen to avoid a gendered `Našel jsi`);
  `lb` imperatives of verbs the catalog had not used in the singular (`Kréi` for `kréien` in
  `api.subtitle` and the `api.endpoints.*` lines, `Gëff … an` in `query.placeholder`, `Rechen … ëm` in
  `settings.convertUnitsHint`, `Fro … of` in `query.hint`) and `iwwerlee dir` in `support.donateText`;
  the `lb` and `cs` informal forms in general.

- The thirteen weather words of the forecast's day cards (`meteogram.chart.weather.*`, GH-3186), in all
  four locales. Least certain: `de-hh` `Dunnerwedder`, `Niesregen`, `Newel`, `Deelwies wulkig`,
  `Stoff- oder Sandstorm`, `Sneedrieven`; `lb` `Gewitter`, `Niselreen`, `Deelweis wollekeg`,
  `Schnéigestéber`; `cs` `Polojasno` for "partly cloudy"; `pl` `Zamieć śnieżna`.
  The funnel cloud (`meteogram.chart.weather.funnelCloud`, GH-3965), in all four locales: `de-hh`
  `Trechterwulk`, `lb` `Trechterwollek`, `cs` `Nálevkovitý oblak` (against `Trychtýřovitý oblak`), `pl`
  `Lej kondensacyjny`.

- The footer link to the third-party licences (`footer.licenses`, GH-3469), in all four locales. Least
  certain: `de-hh` `Lizenzen vun annere` and `lb` `Lizenze vun Drëtten` ("licences of others"); `cs`
  `Licence třetích stran` and `pl` `Licencje stron trzecich` are the usual forms of "third-party licences".

- **Machine-made**: the strings of the app's shell and its search (`shell.*`, GH-3518: the skip link, the
  navigation's groups, the search and its command palette, the one-line purposes of the support, legal,
  documentation, GitHub and PyPI entries) were written by a language model (Claude) in **all ten locales
  besides `en`**, `de` included, and no person has read them. Least certain: `de-hh` `Warktüüch` (tools),
  `Naslaan` (reference), `todrapen deist`; `lb` `Instrumenter` (tools), `Noschloen` (reference), `Prognos`;
  `pl` `Informacje` and `cs` `Příručka` for "Reference"; `da` `Udsigt` for a forecast, as the catalog has it.

- **Machine-made**: the strings of "Ask the weather" on the home page (`ask.*`, GH-3518: the four questions, the
  verdicts and the lines under them, the chart captions, the search of a place) were written by a language model
  (Claude) in **all ten locales besides `en`**, `de` included, and no person has read them. Least certain: `de-hh`
  `Fraag dat Weer`, `Oort ännern`; `lb` `Fro d'Wieder`, `Méintlech Mëttelwäerter`; `pl` and `cs` for the verdicts
  of the summer question (`Tak, o {anomaly} °C cieplej`), and in every language the Beaufort wording of the wind
  verdicts (calm, breezy, windy, stormy), which follows no official word list.

- **Machine-made**: the strings of the season question's choices (`ask.season.*`, `ask.q.season`, GH-3764, step 2a: the season and
  reference-period selects, the four season names with their agreement, the cold-winter verdicts, the disabled normals' reasons) were
  written by a language model (Claude) in **all ten locales besides `en`**, `de` included, and no person has read them. The season
  words carry the grammar (`ask.season.last.*` and `ask.season.warmth.*` hold the article, the verb and the adjective that agree with
  each season), so no sentence is written per season. Least certain: `de-hh` (`Fröhjohr`, `Harvst`, `köller`, `Johrestied`,
  `Fröhjohrn`); `lb` (`Joreszäit`, `Hierschter`, `Fréijoeren`; the genders of the four seasons were looked up in the LOD: Fréijoer neuter, the other three masculine, so `dat lescht Fréijoer`); `cs` (`Byl minulý podzim`, `Roční období`); `pl` (`Pora roku`,
  `zimniejsza`); `da` (`sæson` in the sentences where the name of the season would need a case); `es` (`estaciones del año`, to keep
  `estaciones` from reading as stations); `it` and `es` (`in più del solito`, `por encima de lo normal`, chosen so that no verdict has to
  agree in gender with the season).

- **Machine-made**: the strings of the day question's measure (`ask.day.*`, `ask.q.day.*`, GH-3764, step 2b: the measure select and its five
  options, the five questions, the verdicts of sun, rain, heat and cold and snow, the lines under them, the chart captions, the reasons of
  a greyed-out measure) were written by a language model (Claude) in **all ten locales besides `en`**, `de` included, and no person has
  read them. Each measure has a sentence of its own for the question (`ask.q.day.sun`, ...) and not one sentence with the measure as a
  word, because the grammar of French, Spanish, Italian, Polish and Czech changes with it ("Quel vent a-t-il fait", "Combien de soleil
  y a-t-il eu", "¿Hubo nieve?", "Ile padało", "Ležel sníh"). The names of the days that DWD names (`ask.day.class.*`, the verdicts of heat
  and cold) follow the national service where the model knew its word (`pl` IMGW: `dzień upalny`, `dzień letni`, `noc tropikalna`,
  `dzień mroźny`; `cs` ČHMÚ: `tropický den`, `letní den`, `tropická noc`, `ledový den`, `mrazový den`; `nl` KNMI: `zomerse dag`, `ijsdag`,
  `vorstdag`, `tropische nacht`) and are a literal rendering elsewhere. Least certain: the label of the select (`Meetgröött` `de-hh`,
  `Miessgréisst` `lb`, `Grandezza` `it`, `Grootheid` `nl`, `Wielkość` `pl`, `Veličina` `cs`, `Medida` `es`, `Måling` `da`); the
  sun verdicts (`Deelwies sünnig`, `Wiesselhaft`, `Dystert`, `Zataženo`); `fr` `jour sans dégel` for an ice day and `journée chaude` for
  a hot day; `es` `día de hielo` and `día de helada`; `da` `tropenat`, `isdag` and `en hed dag`; `lb` `Hëtztdag`, `Äisdag`; `de-hh`
  throughout.

- **Machine-made**: the strings of the map tool (`mapTool.*`, `nav.map`, `shell.stationsMap` and `shell.stationOnMap`,
  `seo.pages.map`, GH-3650: the chips, the panel, the cards' notes and links, the about text) were written by a language
  model (Claude) in **all ten locales besides `en`**, `de` included, and no person has read them. Least certain: `de-hh`
  (`Utsicht-Stationen`, `Söök di … ut`, `opmaken`, `Pielentasten`, `Seehööch`); `lb` (`Prognosstatioune`, `Schicht`,
  `Feilen` for the arrow keys, `ewech`); `pl` and `cs` (`Wybrano: {name}` and `Vybráno: {name}` for "chosen", `n.p.m.` and
  `n. m.` for "above sea level"); and in every language the sentence of the about text that explains the keyboard.

- **Machine-made**: the strings that tell a farther station from a nearer one on the map (`mapTool.legend*`,
  `mapTool.whyFarther`, `mapTool.whyFartherNoEnd`, `mapTool.pickCloser`, `mapTool.pickedCentre`,
  `mapTool.pickedPlaceAddress`, `mapTool.pickedStationPlace`, GH-3875) were written by a language model (Claude) in
  **all ten locales besides `en`**, `de` included, and no person has read them. Least certain: `de-hh` (`Meldt nich
  mehr`, `De dichtste Station`, `Dichter bi:` for "closer", `statts`, `Oort`); `lb` (`Zeechenerklärung`,
  `Huet opgehalen`, `Méi no`); `pl` (`Przestała działać`, `Nadal działa`: a station is feminine) and `cs`
  (`Přestala hlásit`), and the case of the station's name after `Położenie stacji` and `Poloha stanice`.

- The note of a partial day in the forecast's day cards and rows (`meteogram.chart.dayFrom`, `dayUntil`,
  `dayFromUntilSpoken`, GH-4912: "from {time}", "until {time}", "from {from} until {until}"), written by a language model (Claude) in
  **all ten locales besides `en`**, `de` included, and read by no person. Least certain: `de-hh` `af` and `bet`, `lb`
  `vu {time} un`, `da` `indtil`, and `it` `dalle` and `alle` before an hour that is read with an elided article
  (`01:00`).

- **Machine-made**: the strings of the station picker's toggle and chips (`stationSelection.modeLabel`, `modeList`,
  `modeMap`, `selectedStation`, `removeStation`, `announceList`, GH-3877), written by a language model (Claude) in **all ten locales
  besides `en`**, `de` included, and read by no person. Least certain: `de-hh` `Lieste` for "list" and `wegmaken`;
  `lb` `Lëscht` and `ewechhuelen`; `cs` `Seznam` and `Odebrat {name} z výběru`; `pl` `Usuń {name} z wyboru`; `it`
  `Elenco` against `Lista`; `de-hh` `Stationssöök` and `lb` `Statiounssich` for "Station search".
- **Machine-made**: the strings of the heavy rainfall's station group (`place.stationsGroup`, `stationId`, `placesUnavailable`, `searchingStations`,
  `searchFailed`, `fieldPlaceholderStations`, `fieldHelpStations`, `kostra.pointStation`, `kostra.placeLabel`, GH-4663), written by a language
  model (Claude) in **all ten locales besides `en`**, `de` included, and read by no person. Least certain: `de-hh` `verfögbor`
  (`Oorten sünd jüst nich verfögbor.`), `Stationen warrt söcht …`, `Oorten warrt söcht …` (`ask.placeSearching`, which was `Öörd warrt söcht …` and now
  agrees with `shell.placesGroup`) and `Stationen leten sik jüst nich söken.`; `lb` `Statioune gi gesicht …` and `wat s de wiels`; `pl` and `cs` the
  group `Stacje DWD` / `Stanice DWD` and the line `Stacja {id}` / `Stanice {id}` that has no "DWD" or "ID" in it.
- **Machine-made**: the intro of each of the eight tools (`i18n/about/<tool>.<locale>.md`, 88 files, GH-4672: what the tool shows, an
  example and two to four questions, loaded by `utils/tool-intros.ts`) was written in English by Claude from the About texts of the app
  and the documentation, and translated by a language model (Claude) into **all ten locales besides `en`**, `de` included, and no person
  has read them. `tests/unit/tool-intros.test.ts` holds each to the English one for its links, its code and its number of questions, not
  for its words. Least certain: in every language the words for the radar's "skill" of a nowcast (`radar.*`: `Güte`, `destreza`, `abilità`,
  `zdatnost`, `dygtigheden`), for a forecast "run" (`forecast.*`: `cycle`, `ciclo`, `běh`, `kørsel`, `Modelllaaf`, `przebieg`; `nl` leaves
  `run`) and for the chip of the map; `de` `Bemessungsregen` and `Datenbetrachter`, `Starkregen gibt … an`; `fr` `précipitation de projet`,
  `Les Fortes pluies donnent …`, `barbules`; `es` `desviaciones típicas`, `balsas de retención`; `it` `fognature`, `Incorporare` (the link
  text of Embedding); `pl` `opad miarodajny`, `deszcz 100-letni`, `Duże wybory` and `cs` `Velké výběry` (the link text of the Explorer's
  Large selections), `cs` `Sumarizace`; `nl` `de Verwachting` for the tool; `da` `Udsigt`
  and `dimensioneringsnedbør`; `de-hh` `Datenwieser`, `Weertendetails`, `Slöög` (a loop), `Sietstweert`, `Seekerheitstoslag`, `Reedschap`
  and `nich inbuut` (not implemented); `lb` `Datebetrachter`, `Schleef`, `Widderkéierperiod`, `Sécherheetszuschlag`, `Androg`, `Ufro-Säit`.
  The headings of the example (`Beispiel`, `Bispill`, `Beispill`) are in none of the catalogs.
  The numbers of an intro are written as its language writes them (`500.000`, `67,9`, `500 000` with a narrow no-break space in `fr`, a no-break space in `pl` and `cs`;
  `de-hh` as `de`, `lb` as German in Luxembourg), the coordinates of the Berlin example keep the point, and `tests/unit/tool-intros.test.ts` holds them to `Intl`;
  `pl` `w Berlinie` and `cs` `v Berlíně` decline the name once, which no catalog string does for a place.
  The line of the documentation (`shell.desc.docs`) now names the web app first ("How to use the web app, the Python library, …"), written by the same model in
  all ten locales: least certain `de` and `de-hh` `Web-App`, `it` `app web` and `pl` `aplikacji internetowej`, which the catalogs have no word for.
- **Machine-made**: the sentences every tool shows where its result will be (`toolPlaceholder.*`, `history.noneFound`) and the
  titles of the setup cards (`cardTitle.*`, `parameterSelection.title`, GH-3850) were written by a language model (Claude)
  in **all ten locales besides `en`**, `de` included, and no person has read them. Least certain: `de-hh` `Oort un Tietruum`
  and `Chronik`; `lb` `Plaz a Period` and `Historique`; `pl` `Miejsce i okres`; `cs` `Místo a období`; and in every
  language "Place and period" (the Explorer's card, where an interpolation takes a point and not a station).

- **Machine-made**: the two strings of the "Stored" control of "Use my location" (`location.stored`, the word on the chip, and
  `location.storedLabel`, its accessible name, which opens with that word, GH-4011) were written by a language model (Claude)
  in **all ten locales besides `en`**, `de` included, and no person has read them. Least certain: `de-hh` `Bewahrt` (the note
  says `bewahrt` for "stays in this browser"); `lb` `Gespäichert`; `pl` `Zapisana` and `cs` `Uložená`; and in `fr`, `es`, `it`,
  `pl` and `cs` the feminine (`Mémorisée`, `Guardada`, `Salvata`, `Zapisana`, `Uložená`), which agrees with the language's word
  for the position (`position`, `ubicación`, `posizione`, `lokalizacja`, `poloha`), which the chip leaves out.
- **Machine-made**: the alert of "Use my location" for a browser that refuses to keep the position (`location.notKept`, GH-4014)
  was written by a language model (Claude) in **all ten locales besides `en`**, `de` included, and no person has read it.
  The second sentence names the position again (not "it"), so that it cannot read as the browser. Least certain: `de-hh`
  `verlööft` and `warrt` (the chip says `Bewahrt`, so the verb is `bewahren`; `De Standort` for the masculine article);
  `lb` `erlaabt` and `gëtt just fir`; `cs` `neumožnil` and `Poloha se použije`; `da` `tillod ikke, at`.
- **Machine-made**: the status of "Use my location" for a stored position that was deleted because the browser's permission
  was found withdrawn (`location.withdrawn`, GH-4014) was written by a language model (Claude) in **all ten locales besides
  `en`**, `de` included, and no person has read it. Least certain: `de-hh` `verlööft`, `wegmaakt worrn` and `bewahrte`
  (the chip says `Bewahrt`); `lb` `erlaabt`, `gouf déi gespäichert Positioun geläscht` and `Site`; `cs` `už ... nepovoluje`
  and `smazána`; `da` `tillader ikke længere`; `nl` `staat ... niet meer toe`.
- **Machine-made**: the banner of the provider selection for a backend that could not be reached
  (`parameterSelection.backendUnreachable`, GH-4042) was written by a language model (Claude) in **all ten locales
  besides `en`**, `de` included, and no person has read it. It says "provider" with the locale's word and names no
  one, so it needs no address. Least certain: `de-hh` `weer nich to recken` (the catalog's `utreken` and `ümreken` are "calculate", so `recken` is a guess at
  "reach") and `laat sik … wiesen`; `lb` `war net
  erreechbar` and `ugewise ginn`; `pl` `połączyć z backendem`; `cs` `Backend není dostupný`; `fr` `injoignable` and
  `listés`; and in every language whether "could not be reached" is right for a 5xx, where the backend answered.

Nothing here says the other locales (`en`, `de`, `fr`, `es`, `it`, `nl`, `da`) were reviewed by a
native speaker either; these four are the ones known not to have been.

## Decided

Decided by the maintainer on 2026-11-23 (GH-2610) from the open list of the fourth pass, and applied
in the catalogs and glossaries; the rows left the "Open" list.

| Locale | Key | Was | Now |
| --- | --- | --- | --- |
| `de` | glossary `precipitation_amount`, `precipitation_amount_max`, `precipitation_amount_max_30min` | `Niederschlagsmenge` (`Maximale ...`, `... (30 min)`) | `Niederschlagshöhe`, DWD's term, as the other precipitation labels (`Maximale ...`, `... (30 min)`) |
| `de-hh` | snow, in the UI and the glossary | `Snéé`, `Snéedeek`, `Schnee` | `Snee`, `Sneedeek` (the plant `Schneeglöckchen` is German and stays) |
| `de-hh` | fresh snow | `Neeschnee`, `Neeschneehööch`, `Neeschnee-Wateräquivalent` | `Niesnee`, `Niesneehööchde`, `Niesnee-Wateräquivalent` |
| `de-hh` | snow depth | `Snééhööchd`, `Snehööch` | `Sneehööchde` (the UI had it already) |
| `de-hh` | height in a compound | `-hööch`, `-hööchd` (`Seehööchd`, `Grashööch`, `Bülgenhööch`, `Pegelhööch`, `Stationshööchd`, ...) | `-hööchde`; the bare `Hööchd` and the `Hööchst-` of "highest" are other words and stay |
| `de-hh` | hill (radar ground echoes, `radar.de-hh.md`, GH-4734) | `Heuvel` (Dutch/Westphalian) | `Anhöchten` (`Anhöchte`, de.wiktionary's Low German for Hügel next to `Barg`): a landform, not a height, so it is not the `-hööchde` of a measured height |
| `de-hh` | degree in a compound; day and hour | `Köhlgraddaag`, `Heizgraddaag`, `Köhlgradstunnen`, `Gradstünnen`, `Graddag Celsius`, `Swoorgrad` | `Köhlgraaddaag`, `Heizgraaddaag`, `Köhlgraadstünn`, `Graadstünn`, `Graaddaag Celsius`, `Swoorgraad`; the day is `daag` and the hour `stünn`, as most of them had it |
| `de-hh` | humidity | `Luftfuchtigkeit`, `Fuchttemperatur`, `Fuchtigkeit`, `Fuchtthermometer`, `fuchten` | `Luftfüchtigkeit`, `Füchttemperatur`, `Füchtigkeit`, `Füchtthermometer`, `füchten` |

## Open: not decided

Not decided here, and the text is left as it is. The review table with the proposals is in the pull
request that added this file, and the issue it belongs to is
[GH-2610](https://github.com/earthobservations/wetterdienst/issues/2610).

- `nl`: `waarneming` (glossary, one label) and `observatie` (the UI) are both used for "observation".

The third pass of GH-2610 read the strings added since the second one (the `ask.*`, `mapTool.*`,
`shell.*`, `location.*` and `settings.*` texts, those of #3459 in `pl`, `cs`, `lb` and `de-hh`) and
the glossaries once more, against `en`, this file and the other texts of the same catalog. It
changed only what is wrong by the evidence of the catalog itself (a typo, a case or preposition
that is wrong, a text that drops what `en` says, a word spelt differently in the same file or the
glossary, a term of this file); the rest is in the tables below.

The review of GH-2610 fixed what could be shown to be wrong without a native speaker: the claim of
"no limit" in `home.dataIntro` after the rate limit, a formal address in the `es` catalog, a word
for the same thing in two forms (endpoint, station history, elevation), the quotation marks and
apostrophes that each language sets its own way, French spacing, and a few sentences that were not
grammatical. What follows it left, each with a suggestion. A suggestion is a proposal from a reader of
the language, not a decision; `pl`, `cs`, `lb` and `de-hh` are as unreviewed as before.

| Locale | Key | Now | Suggestion | Sure |
| --- | --- | --- | --- | --- |
| `lb` | `stripes.showDataAvailability`, `stripes.plotDataAvailability` | `Datverfügbarkeet` | `Disponibilitéit vun den Daten` | medium |
| `lb` | `api.endpoints.history`, `history.subtitle`, `history.lb.md`, `history.deviceHistory`, `history.colDeviceType`, `history.colDeviceHeight` | `Gerät`, `Geräter`, `Gerätehistorique` (the LOD lists `Gerät` too, so it is not wrong, only the one German-looking word of the history page) | `Apparat`, `Apparater`, `Apparatehistorique` | low |
| `lb` | `home.featureAnalysisTitle` | `Resumé`, where the rest of the catalog writes `Resümee` | one spelling | medium |
| `lb` | `impressum.disclaimerTitle` | `Haftungsausschloss` (German) | a Luxembourgish word for the disclaimer | low |
| `de-hh` | `nav.history`, `history.title`, `history.subtitle`, `history.aboutButton`, `history.stationHistoryTitle` | `Chronik`, `Stationschronik`, where the rest of the page says `Verloop` | one word, `Verloop` as `de` now has `Verlauf` | medium |
| `de-hh` | `common.backendError`, `support.reportTitle`, `history.error`, `api.endpoints.history` | `Fehler`, `fehlende` where the catalog also has `Feller` | the Low German spelling | low |
| `pl` | `support.reportText` | `Znalazłeś/-aś błąd?` (gendered) | `Czy znaleziono błąd?` | low |
| `pl` | `widget.poweredBy` | `Obsługiwane przez` ("served by") | `Działa dzięki` | low |
| `cs` | `glossary.noResults`, `providers.noResults` | `Hledání neodpovídá žádný parametr.` | `Hledanému výrazu neodpovídá žádný parametr.` | low |
| `fr` | `ask.rain.chance` | `Plus forte probabilité de pluie sur une heure : {chance}.` ("over one hour") | `pour une heure donnée` ("in any hour") | medium |
| `fr` | `meteogram.chart.weather.blowingSnow`, glossary `weather_type_blowing_drifting_snow` | `Poudrerie` (UI, the Canadian term) next to `chasse-neige` (glossary) | one word; Météo-France writes `chasse-neige`, which alone also means a snowplough | low |
| `fr` | `meteogram.chart.weather.sleet` | `Pluie et neige` | `Pluie et neige mêlées` (Météo-France) or `Neige fondue` (the glossary) | low |
| `es` | `ask.placePlaceholder`, `ask.placeHint` | `pueblo` (village) where en says "town" | `localidad` | medium |
| `es` | `settings.bar.hint` | `la barra del pie de la pantalla` | `la barra inferior de la pantalla` | medium |
| `es` | `ask.rain.chance` | `Mayor probabilidad de lluvia en una hora` ("within one hour") | `en una hora cualquiera` | low |
| `es` | `settings.bar.hint`, `settings.bar.instructions`, `settings.bar.instructionsHeader` | `por su asa` for a drag handle | the control's usual UI term (`por el control de arrastre`) | low |
| `it` | `ask.rain.chance` | `Probabilità di pioggia più alta in un'ora` ("within one hour") | `in una singola ora` | low |
| `it` | `meteogram.chart.weather.sleet`, `meteogram.chart.weather.clear`, `ask.wind.calm` | `Nevischio` (light dry snow), `Soleggiato`, `Calmo` | `Pioggia mista a neve`, `Sereno` (Aeronautica Militare), `Calma` (the Beaufort word) | low |
| `pl` | `ask.wind.context` | `Dni wokół z silniejszymi porywami` | `Pobliskie dni z silniejszymi porywami` | low |
| `cs` | `ask.season.last.*` | `minulé léto` / `minulý podzim` / `minulá zima` (the first suggestion of the row, taken up in GH-3764) | `poslední` was the wording before; `minulé` reads as "last", not "final", but no person has read it | low |
| `lb` | `seo.pages.explorer` | `liest d'Miessungen` (third person) | `lies d'Miessungen` (the singular imperative, as the other verbs of the sentence); `luet` in `home.featureExportDesc` is the same form | high that it is the third person |
| `lb` | `providers.attribution` | `Quellenangab` (German) | `Quell, déi du uginn muss` | medium |
| `lb` | `ask.placeSearching`, `ask.placeFailed`, against the other `ask.place*` and `api.endpoints.interpolate` | `Plaze` and `Uert` for "place" on the same page | one word (`Uert`, plural `Uerter`, or `Plaz`) throughout | medium |
| `lb` | `explorer.lb.md` | `verständlech` ("understandable") where en says "reasonable" | `vernünfteg` | medium |
| `lb` | `meteogram.chart.weather.drizzle`, `meteogram.chart.weather.blowingSnow` | `Niselreen`, `Schnéigestéber` | `Sprëtzreen`, `Schnéidreiwen` as the glossary has them | low |
| `lb` | `forecast.lb.md`, `meteogram.chart.axisPrecip`, against `seo.pages.meteogram`, `seo.pages.stripes` and the glossary (about 90 labels) | `Néierschlag` and `Nidderschlag` both | one spelling | medium |
| `de` | `map.de.md` | `das Feld daneben`, `Das Feld zeigt` (reads as an input field) | `Bereich`, as `meteogram.chart.panels` has it | medium |
| `de` | `ask.placeLabel` | `Gefragt für` | `Frage zu` | medium |
| `de` | `location.note` | `... bleibt er in diesem Browser gespeichert` (`er` has no antecedent) | name the Standort in the first sentence | low |
| `de-hh` | `dataViewer.limitNarrow`, `limitNarrowPoint`, `limitStationsBody`, `mapTool.pickedCentre` | `Wähl`, `utwählt` (German forms) next to `utsöcht` | `Söök ... ut` and `utsöcht` throughout | medium |
| `de-hh` | `ask.season.usual` | `Nich würklich: so warm as anners.` | add the "about" of en (`ungefähr`, `rund`) | medium |
| `de-hh` | `location.*`, `footer.privacy`, `location.privacyLink` | `Standort`, `ungefähr`, `Datenschutz`, `Rückt` (German words) | Low German words where there are any (`Standoort`/`Städ`, `rund`) | low |
| `de-hh` | `mapTool.count`, `shell.results`, `mapTool.results` | `Wiest Stationen: {shown}`; `Resultaten` next to `Ergebnisse` in the older texts | a participle (`Stationen wiest`); one word for "results" | low |
| `nl` | `location.denied` | `Om haar toe te staan` | `Om dit toe te staan` | medium |
| `nl` | `mapTool.legendStopped` | `Is gestopt` | `Meldt niet meer`, to pair with `Meldt nog` | medium |
| `nl` | `seo.title`, `seo.description`, `seo.noscript`, `seo.pages.providers` | `data` (the catalog says `gegevens` 51 times) | `gegevens` | low |
| `da` | `ask.wind.context` | `Dage omkring med kraftigere vindstød` | `Omkringliggende dage med kraftigere vindstød` | medium |
| `da` | `ask.placeFailed` | `Stederne kunne ikke søges.` | `Der kunne ikke søges efter steder.` | medium |
| `da` | `mapTool.legendStopped` | `Er stoppet` | `Måler ikke længere`, to pair with `Måler stadig` | medium |
| `de-hh` | `location.denied`, `location.timeout`, `location.lookupFailed`, against `stationSelection.loadError`, `map.markersNotShown` | `noch mal` (3 texts) and `noch eenmal` (3 texts), the same number in the catalog | one form | low |
| `de-hh` | `meteogram.chart.weather.drizzle` | `Meddelregen`, as the glossary has it (5 labels) | `Niesregen` was the text before the third pass; one word for drizzle | low |
| `de-hh` | `location.unsupported`, `location.unavailable` | `stattdessen` (German); `statts` is a preposition in this file (`mapTool.pickCloser`) | an adverb of Low German for "instead" | low |
| `lb` | `seo.pages.glossary`, `glossary.subtitle` | `mierkt` and `mëst` for "what a parameter measures" | the 3rd person of `miessen` is `mësst`; which form, and whether `mierkt` is right at all | low |
| `lb` | `explorer.modeSummaryDesc`, `map.lb.md`, `history.lb.md` | `gemoossene`, `moossen`, `gemoosse`, `Moossmethoden`, `Moossregëster`, where the rest of the catalog writes `Miessung`, `Miesswäert` | the `Miess-` stem throughout | medium |
| `de-hh` | `processingNote.base`, `processingNote.estimate` (GH-3799) | `Verarbeidt vun wetterdienst: ... in eene eenheitliche Tabell bröcht un de Eenheiten ümrekent, wo se afwiekt.`; `utsöcht oder utrekent` | `Verarbeidt` and `eenheitliche` follow the German: the Low German words for "processed" and "uniform" | low |
| `lb` | `processingNote.base`, `processingNote.estimate` (GH-3799) | `Veraarbecht vu wetterdienst: ... an d'Eenheeten, wou se ofwäichen, ëmgerechent.`; `ausgewielt oder berechent` | `veraarbecht`, `eenheetlech` and the verb at the end of the relative clause | low |
| `pl` | `processingNote.base` (GH-3799) | `dane dostawcy ułożono w jednolitą tabelę` ("arranged into a uniform table") for "reshaped" | `przekształcono w jednolitą tabelę`; `Przetworzone przez wetterdienst` names the tool as the agent | low |
| `cs` | `processingNote.base` (GH-3799) | `data poskytovatele byla uspořádána` | `data` takes `byla` (collective) or `byly` (plural); which one reads better | low |
| `nl` | `processingNote.base` (GH-3799) | `in een uniforme tabel gezet` for "reshaped into a uniform table" | `omgezet naar een uniforme tabel` | low |
| `fr` | `processingNote.base` (GH-3799) | `mises dans un tableau uniforme` for "reshaped into a uniform table" | `restructurées en un tableau uniforme` | low |
| all ten besides `en` | `radar.*` and `processingNote.radar` (GH-3788: the Radar tool's About text, player, legend, status lines and the sentence about what was done to the frames) | written by a language model (Claude), `de` included, and read by no person; the words of the About text (beam height, ground echo, melting snow, extrapolation) are the most technical | a native reader, with the weather service's own words for them | medium |
| `de` | `radar.observed`, `radar.valueObserved` | `Gemessen` for the radar's "observed" (the catalog says `Messwerte`, `Messungen`) | `Beobachtet`, which DWD uses for an analysis | low |
| `de-hh` | `radar.observed`, `radar.valueObserved`, `radar.playerLabel`, `radar.aboutSources` | `Meten` (a guess at the participle of `meten`), `Radarloop` (an English loan), `Quellen` (German) | Low German words for these | low |
| `nl` | `radar.observed`, `radar.valueObserved` | `Waargenomen` where the UI otherwise says `metingen` | `Gemeten`, which settles the `waarneming`/`observatie` question above the same way | low |
| `lb` | `radar.lb.md`, `radar.aboutSources` | `Kënnen` for "skill" of a nowcast, `Verdeelunge vun den Drëpsgréissten` for "drop-size distributions" | the weather service's Luxembourgish words for these | low |
| `pl`, `cs` | `radar.observed`, `radar.valueObserved` | `Zaobserwowane`, `Naměřeno` | `Zmierzone` / `Pozorováno` | low |

The fourth pass (GH-2610) read the 514 strings added or changed since the third in each of the eleven
catalogs (`ask.*`, `radar.*`, `warnings.*`, `stripes.*`, `measurement.*` and `methods.*` keys, `valueDetails.*`,
`meteogram.*` and `mapTool.*` additions) and the 23 new glossary labels in each, against `en` and this file, and fixed
what the catalog itself shows to be wrong (a word different from the glossary's or the page's for the same
thing, a typo, a dropped word, a wrong preposition, a first-person verb in an impersonal catalog, the English
name of "Ask the weather" in `methods.*`). The long texts of `measurement/` and `methods/` exist in `de` and
`en` only; they were checked against each other for numbers (they agree). What it left, with a suggestion:

| Locale | Key | Now | Suggestion | Sure |
| --- | --- | --- | --- | --- |
| `lb` | `mapTool.fullscreenEnter`, `mapTool.fullscreenExit`, `ask.day.dayLabel` | `Vollbild`, `Datum` for "Day" (the LOD has `Gewässer`, `Norden`, `Nordosten`, `Südosten` and the other compass points, `ab` and `wiesselhaft`, so those are Luxembourgish and no longer listed) | Luxembourgish words for full screen and day | low |
| `lb` | `ask.day.noteAskedMeasure`, `ask.season.noteAskedSeason` | `Amplaz gëtt gewisen:` against `Amplaz gewisen:` | one form | low |
| `lb` | glossary (two labels) | `séch` | `sech`, as the UI text writes it | medium |
| `de-hh` | `ask.season.usual` | `Nich würklich: so warm as anners.` | the "about" of `en` is dropped; a Low German word for "roughly" | medium |
| `de-hh` | `ask.day.class.hot`, `ask.day.temperature.hot` | `Heten Dag`, `En heten Dag` | is the bare label `Heten Dag` the right case? | low |
| `de-hh` | `stripes.de-hh.md` | `höchstens 10 fehlen Dag` | `feelen` or `fehlende`: `fehlen` is not an adjective | medium |
| `de-hh` | `shell.moreIn`, `shell.moreOnMap`, `warnings.areasMore`, `ask.explain.licence`, `seo.providerDescription`, `location.*`, glossary `pollen_load_*` (8 labels) | `mehr`, `Lizenz`, `Standort`, `ungefähr`, `Quellenangaav`, `Pollenbelastung, Hasel` (German, equal to `de`) | Low German words where there are any | low |
| `de-hh` | `measurement.topics.observationForecastDerived`, `processingNote.radar` | `Beobachten` | `Utkieken` or `Meten` | low |
| `de-hh` | `meteogram.chart.later`, `dataViewer.chart.later` | `Lattere Stünnen` against `Latter` | one form of "later" | low |
| `de-hh` | `shell.stationEnded` | `to Enn {year}` | does it read as "ended {year}"? | low |
| `fr` | `ask.day.temperature.ice`, `ask.day.class.ice` | `Un jour sans dégel`, `jour sans dégel` | Météo-France's term for an ice day | low |
| `fr` | `seo.kinds.alerts` | `alertes météo`, where the UI says `avertissements` | `avertissements météo` | low |
| `es` | `home.kindForecastsTitle`, `home.kindForecastsDesc`, `home.kindRoadDesc`, `seo.kinds.forecast`, `measurement.topics.observationForecastDerived`, `forecast.es.md` | `predicciones`/`predicción`/`previsión`, where the catalog says `pronóstico` 48 times | one word; AEMET says `predicción` | low |
| `es` | `radar.playerLabel`, `radar.loopTitle`, `radar.loopRange` | `Bucle` | `Animación` or `Secuencia` | low |
| `es` | `radar.cellsSeverity*` | `Intensidad` for "Severity" | `Gravedad`? | low |
| `it` | `measurement.topics.clouds` | `Nuvole`, where the catalog also writes `nubi` (9 against 7) | one word; the meteorological term is `Nubi` | low |
| `it` | `seo.kinds.alerts`, `providers.kindAlertsTitle` | `allerte meteo`, where the warnings panel says `avvisi` | one word | low |
| `es`, `it`, `pl`, `cs`, `da` | `radar.es.md`, `radar.it.md`, `radar.pl.md`, `radar.cs.md`, `radar.da.md` | `destreza`, `abilità`, `umiejętność`, `zdatnost`, `dygtigheden` for the "skill" of a nowcast | the term the weather service uses (`performance`/`accuratezza previsionale`, `skuteczność prognozy`, `úspěšnost předpovědi`, `træfsikkerheden`) | low |
| `pl` | `shell.placeKinds.region` | `Stan lub region` (reads as a US state) | `Kraj związkowy lub region` | low |
| `pl` | `ask.day.snow.depth`, `ask.day.snow.chart`, `ask.day.snow.none` against `meteogram.chart.seriesSnowDepth` and the glossary | `Wysokość pokrywy śnieżnej` next to `Grubość pokrywy śnieżnej` | one word; IMGW writes `wysokość` (extends the glossary row for `snow_depth*`) | medium |
| `pl`, `cs`, `nl` | `warnings.level.1` to `4`, `warnings.panelTitle` | `Wyraźne ostrzeżenie pogodowe`; `Výstraha před nebezpečným počasím` (ČHMÚ: `výstraha před nebezpečnými jevy`); `Opvallende weerwaarschuwing` for DWD's "Markante Wetterwarnung" | the wording of IMGW, ČHMÚ and KNMI | low |
| `nl` | `shell.placeKinds.county` | `District of graafschap` | the word the Dutch use for a German Landkreis | low |
| `da` | `measurement.*`, `methods.*` | `indlæg` for an "entry" (a post) | `emne` or `artikel` | low |
| `da` | `shell.stationsForecast`, `seo.pages.radar`, `radar.forecast`, `radar.da.md` | `udsigt`, where `prognose` is in `seo.kinds.forecast`, `meteogram.chart.*`, `measurement.topics.*` (DMI says `prognose`) | one word for forecast (extends the `Udsigt` item above) | medium |
| `de-hh` | `degree_celsius`, `degree_fahrenheit`, `degree` (unit names), `elevation`, `colElevationM`, `stripes.de-hh.md`, glossary `precipitation_amount*` | `Grad Celsius`, `Grad (°)`; the bare `Hööchd`, `Hööch`; `Boddenfüchtigkeit` next to `Bodenfüchtigkeit` (24 labels); `Nedderslag` for the three amount labels | not covered by the decision of 2026-11-23 (compounds only): `Graad Celsius`, `Hööchde`, one `Bodenfüchtigkeit`, `Nedderslaghööchde` as the other amount labels | low |

The parameter glossaries (`glossary/<locale>.ts`) were read for GH-2610 as well (801 labels in each
of the ten languages, against `en`, this file and the weather service's own terms). What was
shown to be wrong is fixed; what follows is a proposal from a reader, not decided and not applied.
The key is a glossary key (a family is named by its stem, `...` standing for the depths and covers).

| Locale | Key | Now | Suggestion | Sure |
| --- | --- | --- | --- | --- |
| `lb` | `cloud_density`, `explorer.modeInterpolationHow` | `Optesch Wollekendicht`, `Statiounsdicht`: a noun `Dicht` for a density, which the LOD does not list (only the adjective `dicht`) | a Luxembourgish word for density | low |
| `lb` | `*_manual`, `road_surface_condition*`, `precipitation_amount_normal`, `temperature_wind_chill` | `Aebeobachtung`, `Fahrbunn`, `Klimanormalwäert`, `Windchill` | a Luxembourgish word each | low |
| `de-hh` | `annual_*`, `immediate_*`, `temperature_air*`, `temperature_soil*`, `ph_value`, `turbidity` | 91 datasets and 25 parameters equal to `de` (`Jahresmelder: Mais`, `Lufttemperatur`, `Trübung`) | Low German words where there are any; `Jahresmelder`/`Sofortmelder` | low |
| `fr` | `*loamy_silt*` (soil moisture, evaporation, soil temperature) | `limon argileux` (argileux is clayey) | `limon` | low |
| `fr` | `pressure_vapor`, `pressure_vapor_mean` | `Pression de vapeur` | `Tension de vapeur`, the term of Météo-France | low |
| `es` | `*loamy_silt*` | `limo franco` | `franco limoso`, the name of the texture class | low |
| `es` | `count_days_glaze`, `weather_type_glaze_rime` | `Días con hielo`, `hielo o escarcha`: the same word as `count_days_ice` (`Días de hielo`) | a word for glaze ice that is not `hielo` alone | low |
| `it` | `*loamy_silt*` | `limo argilloso` (argilloso is clayey) | `franco limoso` | low |
| `pl` | `temperature_soil_max_*`, `temperature_soil_min_*` | `Maksymalna temperatura gleby ...` (about 100 labels) next to `Temperatura gruntu` for the other soil temperatures; IMGW says `temperatura gruntu` | one word, `gruntu`, with the covers rephrased (`pod gruntem odkrytym` reads badly after it) | low |
| `pl` | `frozen_ground_layer_*` | `Warstwa zmarzliny` (`zmarzlina` is permafrost) | `Przemarznięta warstwa gruntu` (IMGW: `przemarznięcie gruntu`) | low |
| `pl` | `*loamy_silt*` | `pył gliniasty` | the name from the soil texture classes of PTG | low |
| `pl` | `snow_depth*`, `snow_depth_new*` | `Grubość pokrywy śnieżnej`, `Grubość świeżego śniegu` | IMGW writes `wysokość pokrywy śnieżnej` and `wysokość świeżo spadłego śniegu` | medium |
| `cs` | `*loamy_silt*` (soil moisture, evaporation, soil temperature) | `hlinitá hlína` ("loamy loam") | `prachovitá hlína` | medium |
| `cs` | `phenology_bud_swelling` | `Nalévání pupenů` (`nalévání` is the filling of grain and fruit; it may be ČHMÚ's own name of the phase) | `Bobtnání pupenů` if it is not | low |
| `nl` | `water_equivalent_snow_depth*`, `water_equivalent` | `Sneeuwwatergehalte` next to `Waterequivalent versgevallen sneeuw` | one term | low |
| `da` | `sunshine_duration`, `sunshine_duration_*` | `Solskinstimer` (parameter, dataset) next to `Relativ solskinsvarighed` | `Solskinsvarighed` | low |
| `da` | `phenology_turning_green_beginning`, `phenology_panicle_emergence_beginning`, `phenology_tassel_tip_visible` | `Grønnes` (a verb), `Toplysskridning`, `Toppens spids synlig` | `Grønning, begyndelse`; a word for panicle emergence | low |
| `da` | `*loamy_sand`, `*loamy_silt*` | `leret sand`, `leret silt` (`leret` is clayey) | `lerblandet sand` | low |
| `fr` | `weather_type_blowing_drifting_snow` | `chasse-neige` next to the UI `Poudrerie` | see the UI row | low |
| `it` | `phenology_planting_beginning` | `Trapianto, inizio` (transplanting) | `Messa a dimora, inizio` | low |
| `pl` | `weather_type_*` | `Typ pogody`, where `precipitation_form` is `Rodzaj opadu` and `cloud_type` `Rodzaj chmur` | `Rodzaj` or `Typ` throughout | low |
| `cs` | `temperature_wind_chill` | `Pocitová teplota větrem` | `Pocitová teplota (wind chill)` | low |
| `lb` | `phenology_tassel_tip_visible` | `Fändelschéissen, Ufank` (English says "Tassel tip visible", with no "start") | `Spëtz vum Fändel ze gesinn` | low |
| `lb` | `evapotranspiration_last_24h`, `evapotranspiration_potential_*` | `Verdonstung`, `Potenziell Verdonstung` (the label of `evaporation_amount`) | a word of its own for evapotranspiration | low |
| `de, nl, da` | `cloud_height_layer1` | `Wolkenuntergrenze (1. Schicht)`, `Wolkenbasis (1e laag)`, `Skybase (1. lag)`; the "(1st layer)" form of en | the form of layers 2 to 4 (`..., Schicht 1`, `..., laag 1`) | low |
| `nl` | `probability_precipitation_freezing_last_*h` | `Kans op ijzel` (freezing rain only; en says freezing precipitation) | `Kans op onderkoelde neerslag` | medium |
| `nl` | `pressure_vapor`, `pressure_vapor_mean` | `Dampdruk` | `Dampspanning`, the term of KNMI | low |
| `da` | `temperature_air_mean_2m`, `temperature_air_mean_minmax_2m` | `Middellufttemperatur` next to `Gennemsnitlig` in 40 labels | one word for "mean" (`Gennemsnitlig`; `Middelvandføring` is a hydrology term and stays) | medium |
| `da` | `weather_type_blowing_spray`, `annual_autumn_crocus`, `urban_*` | `fygende havskum` (sea foam), `Høst-tidløs`, `Byens nedbør` | `fygende søsprøjt`, `Høsttidløs`, `Nedbør i byområder` | low |

## Review status of the comparison (GH-4826)

The `compare.*` keys, `seo.pages.compare` and the About-less page text of `/compare` were written for the first version of the comparison page by a language
model (Claude) in all ten languages besides `en`, `de` included, and read by no person; the long method text exists in `de` and `en` only (`i18n/compare/`), as
the other long texts of the methods do. The terms follow the table above (Station, Statioun, Estación, ...); the page avoids "period" and "date range" and says
"years" (`Jahre`, `Johren`, `Années`) where it asks for two. What a native reader should look at first:

| Locale | Key | Now | Suggestion | Sure |
| --- | --- | --- | --- | --- |
| `lb` | `compare.*` | the whole group, with the n-rule applied by hand; `Monatswäerter` for "monthly values", `Sonnestonnen` for the sunshine duration | Luxembourgish words for these (the LOD has no `Monatswäert`) | low |
| `de-hh` | `compare.*` | the whole group; `Maandweerten`, `Sünnschien-Duer`, `Nedderslag` | Low German words | low |
| `pl`, `cs` | `compare.honesty.lacked`, `compare.row.*` | the dative of the letter (`Stronie A brakuje`, `Straně A chybějí`) and "by" with a size (`o 0,4 K wyższe`) | a native phrasing | low |
| `fr`, `es`, `it`, `nl`, `da` | `compare.measure.*` | `Jours d'été`, `Días de verano`, `Giorni estivi`, `Zomerse dagen`, `Sommerdage` for DWD's summer days (25 °C) | the weather service's own term where it has one | medium |

