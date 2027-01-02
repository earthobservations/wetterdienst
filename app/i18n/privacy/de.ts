/**
 * The privacy policy (Datenschutzerklärung), in German: the text that is legally binding.
 *
 * It is not in `locales/*.json`, whose eleven catalogs are held to the same keys and are translated by
 * the project's contributors: a legal text is written once in German and once in English by the
 * operator, who answers for both, and reaches the other nine languages as the English one. `en.ts` has
 * the same shape (it is typed by `PrivacyPolicy`), and tests/nuxt/pages/privacy.test.ts holds the two
 * to the same sections.
 *
 * Every statement is one the code or the production deployment shows. Change the text when either
 * changes: a new third party a page loads from, a log, a cookie, a processor.
 */

export interface PrivacySection {
  /** Anchor of the section, the same in both languages */
  id: string
  icon: string
  title: string
  paragraphs: string[]
  /** A list after the paragraphs */
  items?: string[]
  /** One link after the list */
  link?: { label: string, href: string }
  /** More links after `link` */
  links?: Array<{ label: string, href: string }>
}

export interface PrivacyPolicy {
  title: string
  /** Set under the title: the date the text was last revised */
  updated: string
  /** Set under the title in a language that is not the legally binding one */
  binding?: string
  intro: string
  /** The controller (Art. 4 (7) GDPR) is the operator of the Impressum; its details are not repeated here */
  controller: { title: string, text: string, addressLabel: string, emailLabel: string }
  sections: PrivacySection[]
}

export const privacy: PrivacyPolicy = {
  title: 'Datenschutzerklärung',
  updated: 'Stand: 2. Januar 2027',
  intro: 'Diese Erklärung beschreibt, welche personenbezogenen Daten beim Besuch von wetterdienst.eobs.org und bei der Nutzung der REST-API und des MCP-Servers von Wetterdienst verarbeitet werden. Es gibt keine Benutzerkonten, keine Registrierung, keine Analyse- oder Tracking-Dienste und keine Werbung.',
  controller: {
    title: 'Verantwortlicher',
    text: 'Verantwortlicher im Sinne der Datenschutz-Grundverordnung (DSGVO) ist der im Impressum genannte Betreiber:',
    addressLabel: 'Anschrift',
    emailLabel: 'E-Mail',
  },
  sections: [
    {
      id: 'hosting',
      icon: 'i-ph-hard-drives',
      title: 'Hosting und Auftragsverarbeitung',
      paragraphs: [
        'Der Dienst besteht aus zwei Anwendungen: dem Backend (REST-API und MCP-Server) und dieser Web-App (https://wetterdienst.eobs.org). Das Backend hat keine eigene öffentliche Adresse; der Server der Web-App leitet Anfragen an /api und /mcp innerhalb des internen Netzes des Servers an das Backend weiter.',
        'Beide laufen auf Servern der Hetzner Online GmbH (Industriestr. 25, 91710 Gunzenhausen) in Deutschland. Hetzner verarbeitet Daten als Auftragsverarbeiter im Auftrag des Verantwortlichen auf Grundlage eines Vertrags zur Auftragsverarbeitung (Art. 28 DSGVO). Bereitgestellt werden die Anwendungen mit der selbst betriebenen Software Coolify; sie ist kein Dritter.',
      ],
    },
    {
      id: 'logs',
      icon: 'i-ph-notebook',
      title: 'Protokolldaten (Logs)',
      paragraphs: [
        'Das Backend schreibt für jede Anfrage eine Zeile in sein Container-Protokoll. Sie enthält die Anfragezeile mit der vollständigen URL einschließlich Query-String und einen Zeitstempel. Im Query-String stehen die Angaben der Abfrage, etwa Anbieter, Parameter, Stationskennungen und Koordinaten. Die dort angezeigte Client-Adresse ist die interne Adresse des Servers der Web-App, der die Anfrage weiterleitet, nicht die des Besuchers.',
        'Der Reverse-Proxy (Traefik) führt kein Zugriffsprotokoll. Der Server der Web-App schreibt praktisch keine Protokolle. Es gibt keinen Log-Export an Dritte, keine Analyse-Software und keine Auswertung des Datenverkehrs.',
        'Zum Schutz vor Überlastung zählt der Server der Web-App die Anfragen an die Daten-Schnittstellen je Client-Adresse ausschließlich im Arbeitsspeicher, für ein kurzes Zeitfenster (standardmäßig fünf Minuten). Die Zähler werden nicht gespeichert und nicht protokolliert.',
        'Eine feste Speicherdauer ist nicht eingestellt. Die Größe des Container-Protokolls ist begrenzt (höchstens drei Dateien zu je 10 MB je Container); ist die Grenze erreicht, werden die ältesten Zeilen überschrieben. Wie lange eine Zeile erhalten bleibt, hängt daher vom Datenverkehr ab. Spätestens wird das Protokoll gelöscht, wenn der Container bei der nächsten Bereitstellung ersetzt wird (etwa bei jedem Release).',
        'Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO. Das berechtigte Interesse liegt im Betrieb und in der Sicherheit des Dienstes.',
      ],
    },
    {
      id: 'browser',
      icon: 'i-ph-cookie',
      title: 'Cookie und lokaler Speicher im Browser',
      paragraphs: [
        'Die Web-App setzt ein funktionales Cookie und legt Einstellungen im lokalen Speicher (localStorage) Ihres Browsers ab. Es gibt keine Tracking- und keine Werbe-Cookies. Die Web-App leitet Cookies nicht an das Backend weiter.',
        'Cookie und lokaler Speicher sind für die Funktion der Web-App erforderlich (Sprache, Farbschema und Darstellung, die Sie wählen, die Variante der Beispiele in der Dokumentation und die Orte, die Sie speichern) und werden ohne Ihre Einwilligung gesetzt (§ 25 Abs. 2 Nr. 2 TDDDG). Soweit dabei personenbezogene Daten verarbeitet werden, ist die Rechtsgrundlage Art. 6 Abs. 1 lit. f DSGVO. Ausgenommen ist der Eintrag localStorage wd-location: Er wird nur gesetzt, wenn Sie bei „Meinen Standort verwenden“ das Häkchen „Meinen Standort in diesem Browser merken“ setzen, und beruht auf Ihrer Einwilligung (§ 25 Abs. 1 TDDDG; siehe „Standort“).',
      ],
      items: [
        'Cookie wd_lang_pick: speichert die Sprache der Oberfläche. Laufzeit 365 Tage, Pfad /, SameSite=Lax.',
        'localStorage wd_settings: Ihre Darstellungseinstellungen (Parameterbezeichnungen, Einheiten, die Anzeige der Klimastreifen und welche Werkzeuge in der Leiste der Smartphone-Ansicht stehen).',
        'localStorage meteogram.view: ob das Meteogramm als Diagramm, in der kompakten Ansicht oder als Tabelle gezeigt wird. Ein früher gespeicherter Wert von meteogram.compact wird einmalig übernommen und gelöscht.',
        'localStorage wd-station-picker: ob die Stationsauswahl im Explorer, im Verlauf, in der Vorhersage, bei den Klimastreifen, im Vergleich und beim Klima eines Ortes die Liste oder die Karte zeigt (für jedes Werkzeug einzeln).',
        'localStorage wd-place: die Wetterstation, die „Frag das Wetter“ aus Ihrer Position als Ort wählt (Nummer, Name, Position und Region), nur wenn Sie „Meinen Standort in diesem Browser merken“ ankreuzen (siehe „Standort“); der Eintrag wird zusammen mit der Position gelöscht oder wenn Sie bei „Frag das Wetter“ einen anderen Ort wählen (die Position selbst bleibt gespeichert). Ein Eintrag wd-place, den eine frühere Version der Web-App für den von Ihnen gewählten Ort angelegt hatte, wird beim Start einer Seite in die Liste wd-places (siehe unten) übernommen, sofern die Liste Platz hat, und wd-place wird dann entfernt; wo er nicht übernommen werden kann (die Liste ist voll, oder Ihr Browser verweigert das Speichern), bleibt er ungenutzt bestehen, bis es geht, und wird ersetzt, wo die Station Ihres gemerkten Standorts gespeichert wird. Der Eintrag selbst bleibt in Ihrem Browser.',
        'localStorage wd-places: Ihre gespeicherten Orte, höchstens zehn, die Sie selbst mit „Ort speichern“ bei „Frag das Wetter“, in der Wettervorhersage, bei den Klimastreifen, im Vergleich, beim Klima eines Ortes, auf der Stationskarte und beim Starkregen hinzufügen, oder mit dem Suchfeld auf „Meine Orte“ (und mit derselben Schaltfläche oder in der Liste wieder entfernen) oder die aus wd-place übernommen wurden: je eine Wetterstation (Anbieter, Netzwerk, Nummer, Name, Position und Region) oder ein über seinen Namen gefundener Ort (Name, Position und Region, mit Nummer, Name, Position und Entfernung der nächsten Station), die Station nur, wenn sie beim Speichern des Ortes bekannt war, der eigene Name des Ortes oder der Station und der Name, den Sie ihm gegeben haben, ihre Reihenfolge und welcher davon der Standard ist. Der Eintrag selbst bleibt in Ihrem Browser; die Liste steht in keiner Adresse und wird nirgendwohin gesendet; nur die Karte auf „Meine Orte“ verrät OpenStreetMap ungefähr, in welcher Gegend die Orte liegen (siehe „Ressourcen von Dritten (Karte und Bilder)“). Ihre eigene Position gehört nicht dazu (siehe „Standort“). Wenn Sie einen gespeicherten Ort wählen, stehen die Nummer der Station oder die Position des Ortes oder der Station in den Anfragen für die Antworten (siehe „Protokolldaten“), wie bei jedem Ort, den Sie wählen. Die Wettervorhersage öffnet sich mit Ihrem Standardort, wenn ihre Adresse keinen Ort nennt, mit denselben Anfragen. Schreibt die Seite die Wahl in ihre Adresse, schreibt sie die Nummer der Station (place= bei „Frag das Wetter“, station= in der Vorhersage, bei den Klimastreifen und beim Klima eines Ortes, stations= im Explorer und im Verlauf, side= im Vergleich) oder, für einen Ort oder eine Station eines anderen Netzwerks bei „Frag das Wetter“ und in der Vorhersage, dessen Position und eigenen Namen (lat, lon, placeName, placeRegion); im Vergleich steht ein Ort mit seinem Namen und seiner Position (placeName, placeAt) neben der Nummer seiner Station; der Name, den Sie einem gespeicherten Ort gegeben haben, steht in keiner Adresse.',
        'localStorage wd-location: nur wenn Sie bei „Meinen Standort verwenden“ das Häkchen „Meinen Standort in diesem Browser merken“ setzen: Ihre auf etwa 1 km gerundete Position (Breiten- und Längengrad). Anders als die übrigen Einträge wird er nur mit Ihrer Einwilligung gesetzt (siehe „Standort“); der Eintrag selbst bleibt in Ihrem Browser.',
        'localStorage wd-docs-tab: welche Variante der Beispiele in der Dokumentation und auf der API-Seite Sie gewählt haben (Python, Kommandozeile, REST oder MCP), gespeichert erst, wenn Sie eine wählen.',
        'localStorage nuxt-color-mode: das gewählte Farbschema (hell, dunkel oder System).',
      ],
    },
    {
      id: 'location',
      icon: 'i-ph-crosshair',
      title: 'Standort („Meinen Standort verwenden“)',
      paragraphs: [
        'An mehreren Stellen bietet die Web-App die Schaltfläche „Meinen Standort verwenden“ an: in der Stationsauswahl von Vorhersage, Explorer, Klimastreifen, Vergleich, Klima eines Ortes und Stationsverlauf, auf der Karte, auf dem Radar, auf der Starkregen-Seite und bei „Frag das Wetter“. Sie dient dazu, die nächstgelegene Station zu finden, die Karte auf Ihren Standort zu zentrieren und auf der Starkregen-Seite die Niederschlagstabelle der Rasterzelle abzurufen, in der er liegt. Der Standort wird nur abgefragt, wenn Sie die Schaltfläche drücken, nie beim Laden einer Seite, und Ihr Browser fragt zusätzlich nach Ihrer Erlaubnis. Ohne Standort funktionieren die Suche nach Ort oder Stationsname und die Auswahl auf der Karte wie bisher.',
        'Ihr Browser ermittelt die Position, je nach Browser etwa über GPS, WLAN- oder Mobilfunkdaten und gegebenenfalls über den Standortdienst seines Herstellers; darauf hat der Betreiber keinen Einfluss, und es gilt die Datenschutzerklärung des Browser-Herstellers. Die Web-App rundet sie in Ihrem Browser auf zwei Nachkommastellen (etwa 1 km), bevor sie weiterverwendet wird. In der Stationsauswahl von Vorhersage, Explorer und Stationsverlauf und bei „Frag das Wetter“ werden die gerundeten Koordinaten bei jedem Druck auf die Schaltfläche, auch bei einem gemerkten Standort, als Koordinaten der Stationsabfrage an das Backend dieses Dienstes gesendet (siehe „Protokolldaten“). Auf der Starkregen-Seite werden die Koordinaten des Punkts (Ihre gerundete Position, ein gesuchter Ort oder ein auf der Karte angeklickter Ort) als Koordinaten der Abfrage der Niederschlagstabelle an das Backend dieses Dienstes gesendet, jedes Mal, wenn ein neuer Punkt gewählt oder ein Link mit einem Punkt geöffnet wird (ein Wiederholen nach einem Fehler fragt erneut an); ein weiterer Druck auf die Schaltfläche am selben gerundeten Ort sendet nichts. Ihre Position wird nicht in die Adresse der Seite geschrieben. Ein gesuchter oder auf der Karte angeklickter Ort steht dagegen als lat und lon in der Adresse, damit der Link geteilt werden kann; beim Öffnen eines solchen Links gelangen seine Koordinaten mit der Anfrage der Seite an den Webserver dieses Dienstes (siehe „Protokolldaten“) und mit der Anfrage der Niederschlagstabelle an das Backend. Die Schaltfläche „Teilen“ im Kopf der Seite legt einen Link mit dem Punkt nur dann in Ihre Zwischenablage oder reicht ihn an das Teilen-Menü Ihres Geräts weiter, wenn Sie sie drücken. Bei den Klimastreifen, im Vergleich, beim Klima eines Ortes und auf der Karte wird die nächste Station im Browser aus der bereits geladenen Stationsliste bestimmt; die Koordinaten werden dort nicht an das Backend gesendet. Auf dem Radar wird Ihr Standort nur als Markierung angezeigt und die Karte auf ihn zentriert; auch dort werden die Koordinaten nicht an das Backend gesendet, denn das Radar ist für alle gleich. Zentriert die Karte auf Ihren Standort, auf der Karte, auf dem Radar oder auf der Starkregen-Seite, lädt Ihr Browser jedoch die Kartenkacheln dieses Ausschnitts von tile.openstreetmap.org; die OpenStreetMap Foundation erfährt dadurch ungefähr, wo Sie sich befinden (siehe „Ressourcen von Dritten (Karte und Bilder)“). Darüber hinaus werden die Koordinaten nicht an Dritte weitergegeben. Das Backend speichert sie nicht über das übliche Anfrageprotokoll hinaus und verknüpft sie nicht mit anderen Daten.',
        'Die Position bleibt im Arbeitsspeicher der geöffneten Seite und ist nach dem Schließen oder Neuladen der Seite vergessen. Nur wenn Sie das Kästchen „Meinen Standort in diesem Browser merken“ ankreuzen, das unter der Schaltfläche (auf der Karte auf der Stationskarte, auf dem Radar, auf der Starkregen-Seite) erscheint, sobald ein Standort ermittelt wurde, wird die gerundete Position im lokalen Speicher Ihres Browsers abgelegt (localStorage wd-location) und bei einem späteren Druck auf die Schaltfläche ohne erneute Abfrage verwendet, bis Sie unter „Gespeichert“ neben der Schaltfläche (auf der Karte auf der Stationskarte, auf dem Radar, auf der Starkregen-Seite) „Meinen Standort vergessen“ wählen oder Ihr Browser die Freigabe als blockiert meldet. Die nächste Station, die „Frag das Wetter“ aus dieser Position als Ort wählt, wird dann ebenfalls unter wd-place gespeichert und zusammen mit der Position gelöscht, wenn Sie „Meinen Standort vergessen“ wählen, oder wenn Sie bei „Frag das Wetter“ einen anderen Ort wählen (die Position selbst bleibt gespeichert); ohne das Häkchen gilt sie nur für den Besuch.',
        'Rechtsgrundlage der Verarbeitung der Position ist Ihre Einwilligung (Art. 6 Abs. 1 lit. a DSGVO), die Sie durch das Drücken der Schaltfläche und die Freigabe in Ihrem Browser erteilen. Die Speicherung im lokalen Speicher beruht auf Ihrer Einwilligung durch das Setzen des Häkchens (§ 25 Abs. 1 TDDDG). Sie können die Einwilligung jederzeit mit Wirkung für die Zukunft widerrufen (Art. 7 Abs. 3 DSGVO): „Meinen Standort vergessen“ unter „Gespeichert“ neben der Schaltfläche löscht die gespeicherte Position und die mit ihr gespeicherte Station, und wenn Sie die Freigabe in den Einstellungen Ihres Browsers zurücknehmen, ermittelt Ihr Browser Ihren Standort nicht mehr; die gespeicherte Position und die mit ihr gespeicherte Station werden dann gelöscht, sobald die Web-App sie das nächste Mal verwendet und Ihr Browser die Freigabe als blockiert („verweigert“) meldet. Meldet Ihr Browser das nicht, bleiben sie gespeichert, bis Sie „Meinen Standort vergessen“ wählen. Die Rechtmäßigkeit der bis dahin erfolgten Verarbeitung bleibt unberührt.',
      ],
    },
    {
      id: 'third-parties',
      icon: 'i-ph-map-trifold',
      title: 'Ressourcen von Dritten (Karte und Bilder)',
      paragraphs: [
        'Die Web-App lädt Schriften, Symbole und Skripte von ihrem eigenen Server. Nur in den folgenden Fällen fordert Ihr Browser Bilder direkt bei Dritten an. Diese erhalten dabei technisch bedingt Ihre IP-Adresse, den Zeitpunkt und die Angaben Ihres Browsers; außerdem die Adresse dieser Web-App (https://wetterdienst.eobs.org) als Herkunft der Anfrage (Referer) und, bei Kartenkacheln, den angezeigten Kartenausschnitt. Der Betreiber erfährt davon nichts und hat keinen Einfluss darauf.',
        'Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO (Darstellung der Karte und der Profilbilder).',
      ],
      items: [
        'Kartenkacheln von tile.openstreetmap.org (OpenStreetMap Foundation), sobald die Karte zur Auswahl von Stationen, die Karte des Radars oder die Karte der Starkregen-Seite angezeigt wird. Dasselbe gilt für die Karte des Live-Beispiels auf den Dokumentationsseiten zu Interpolation und Zusammenfassung und für die beiden Karten des Explorers zu Interpolation und Zusammenfassung (Wahl des Punktes und verwendete Stationen), die erst geladen werden, wenn Sie sie öffnen. Dasselbe gilt für die Karte auf „Meine Orte“, die angezeigt wird, sobald ein Ort gespeichert ist: Die dann angefragten Kartenkacheln verraten OpenStreetMap ungefähr, in welcher Gegend Ihre gespeicherten Orte liegen.',
        'Die Profilbilder auf der Seite „Über uns“ von avatars.githubusercontent.com (GitHub).',
      ],
    },
    {
      id: 'places',
      icon: 'i-ph-map-pin',
      title: 'Ortssuche (Photon)',
      paragraphs: [
        'Ab drei Buchstaben wird das, was Sie in die Suche (Strg/⌘ K), in die Stationssuche der Vorhersage und des Vergleichs, in die Ortssuche von „Frag das Wetter“, in das Feld „Ort suchen“ des Explorers (Interpolation und Zusammenfassung) und in das Feld „Ort hinzufügen“ auf „Meine Orte“ eingeben, jedes Mal, wenn Sie beim Tippen kurz innehalten (0,4 Sekunden), vom Server der Web-App – nicht von Ihrem Browser – an Photon (photon.komoot.io) gesendet, einen Dienst der komoot GmbH, der Orte anhand von OpenStreetMap-Daten sucht. Es werden dabei auch Zwischenstände Ihrer Eingabe gesendet (zum Beispiel „bad t“ auf dem Weg zu „bad tölz“). Photon erhält dabei den eingegebenen Text, ein Sprachkürzel (de, en oder fr) und die Adresse des Servers der Web-App, nicht aber Ihre IP-Adresse und nichts sonst über Sie: keine Cookies, keine Angaben Ihres Browsers, keinen Referer. Ein Text wird nicht gesendet, wenn er weniger als drei Buchstaben hat oder wie eine Position aussieht: wenn er eine Dezimalzahl, ein Grad- oder Minutenzeichen, zwei Zahlen, einen einzelnen Buchstaben neben einer Zahl oder ein Wort für Breite oder Länge mit einer Zahl enthält. Der Server der Web-App behält die Antworten samt dem Text, zu dem sie gehören, 24 Stunden im Arbeitsspeicher, um denselben Text nicht erneut abzufragen, und führt kein Protokoll darüber, wer wonach gefragt hat. Ein Ort, den Sie wählen, wird nicht erneut an Photon gesendet: Seine Position (auf vier Nachkommastellen) wird als Koordinaten der Stationsanfrage, die die nächstgelegenen Stationen findet, an das Backend dieses Dienstes gesendet (siehe „Protokolldaten“), und in der Vorhersage, in „Frag das Wetter“ und im Explorer steht sie in der Adresse der Seite (lat, lon, placeName, placeRegion), damit ein Link, den Sie weitergeben, den Ort ohne neue Suche zeigt. Im Vergleich wird der Ort in Ihrem Browser in seine Station umgesetzt, dafür wird nichts an das Backend gesendet, und sein Name und seine Position stehen in der Adresse der Seite (placeName, placeAt). Was komoot mit den Anfragen macht, liegt außerhalb des Einflusses des Betreibers; dafür gelten die Hinweise von komoot.',
        'Rechtsgrundlage ist Art. 6 Abs. 1 lit. f DSGVO. Das berechtigte Interesse ist, dass sich ein Ort anhand seines Namens finden lässt. Die Anfrage lösen Sie selbst durch Ihre Eingabe aus; weil sie vom Server und ohne Ihre IP-Adresse gestellt wird, ist der Eingriff gering.',
      ],
      link: { label: 'photon.komoot.io', href: 'https://photon.komoot.io' },
      links: [{ label: 'komoot.com/privacy', href: 'https://www.komoot.com/privacy' }],
    },
    {
      id: 'links',
      icon: 'i-ph-arrow-square-out',
      title: 'Externe Links',
      paragraphs: [
        'Die Web-App verweist auf Seiten Dritter, etwa GitHub, PyPI und die Dokumentation. Erst wenn Sie einem solchen Link folgen, werden Daten an den jeweiligen Anbieter übertragen; dort gilt dessen Datenschutzerklärung.',
      ],
    },
    {
      id: 'weather-data',
      icon: 'i-ph-cloud-sun',
      title: 'Wetterdaten der Anbieter',
      paragraphs: [
        'Das Backend ruft die Wetterdaten bei den offenen Datendiensten der jeweiligen Anbieter ab (etwa Deutscher Wetterdienst und NOAA). Daten der Besucherinnen und Besucher werden dabei nicht weitergegeben. Das Backend meldet sich mit dem User-Agent „wetterdienst/<Version> (<Betriebssystem>)“; er enthält keine personenbezogenen Angaben.',
      ],
    },
    {
      id: 'mcp',
      icon: 'i-ph-robot',
      title: 'Nutzung über Claude (MCP)',
      paragraphs: [
        'Wird der MCP-Server über Claude genutzt, kommen die Anfragen von den Servern von Anthropic. Der Betreiber sieht daher die Adresse von Anthropic, nicht die der Endnutzerin oder des Endnutzers. Der Inhalt der Unterhaltung erreicht den Betreiber nicht, nur die Argumente, die Claude für den Aufruf eines Werkzeugs wählt (etwa Anbieter, Parameter und Stationen). Sie stehen im Protokoll wie jede andere Anfrage. Die Verarbeitung der Unterhaltung durch Anthropic liegt außerhalb des Einflusses des Betreibers; dafür gelten die Datenschutzhinweise von Anthropic.',
      ],
    },
    {
      id: 'recipients',
      icon: 'i-ph-share-network',
      title: 'Weitergabe an Dritte',
      paragraphs: [
        'Eine Weitergabe von Daten an Dritte findet nicht statt, mit Ausnahme des oben genannten Auftragsverarbeiters Hetzner und, für die Ortssuche, von komoot (Photon), das kein Auftragsverarbeiter des Betreibers ist, sondern den eingegebenen Text selbst erhält (siehe „Ortssuche (Photon)“). Die im Abschnitt „Ressourcen von Dritten“ genannten Anbieter erhalten Daten unmittelbar von Ihrem Browser, nicht vom Betreiber.',
      ],
    },
    {
      id: 'rights',
      icon: 'i-ph-scales',
      title: 'Ihre Rechte',
      paragraphs: [
        'Sie haben nach der DSGVO das Recht auf Auskunft (Art. 15), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung der Verarbeitung (Art. 18) und Widerspruch gegen die Verarbeitung auf Grundlage berechtigter Interessen (Art. 21). Wenden Sie sich dazu an die oben genannte E-Mail-Adresse.',
        'Sie haben außerdem das Recht, sich bei einer Aufsichtsbehörde zu beschweren (Art. 77 DSGVO). Zuständig ist der Hamburgische Beauftragte für Datenschutz und Informationsfreiheit (HmbBfDI).',
      ],
      link: { label: 'datenschutz-hamburg.de', href: 'https://datenschutz-hamburg.de' },
    },
  ],
}
