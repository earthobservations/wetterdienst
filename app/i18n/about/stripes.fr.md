Les bandes climatiques, aussi appelées bandes du réchauffement, montrent comment le climat d'une station a changé. Chaque bande est une année : pour la température, bleue pour une année plus fraîche que la référence et rouge pour une plus chaude ; pour les précipitations, brune pour une année plus sèche et bleu-vert pour une plus humide. L'outil les dessine pour la température ou pour les précipitations des années d'une station du service météorologique allemand (DWD), et dans le monde entier pour les stations de GHCN daily de NOAA, dont il construit les années à partir des valeurs quotidiennes selon les règles de l'OMM.

Les couleurs suivent la méthode d'Ed Hawkins : la moyenne de 1971 à 2000 est le centre de l'échelle, qui s'étend sur 2,6 écarts types (calculés de 1901 à 2000) de chaque côté en 16 couleurs. Elles sont calculées à partir de tout le relevé de la station, de sorte qu'une année garde sa couleur quelles que soient les années affichées. En plus des bandes, la page dessine des barres et un tableau de chaque année avec sa valeur, son écart et sa classe.

## Exemple

Le relevé de Hohenpeißenberg (station DWD 02290) remonte à 1781 : [ses bandes depuis 1781](/stripes?station=02290&start_year=1781) vont jusqu'à la dernière année complète.

## Questions

### Pourquoi une année est-elle vide ?

Une année sans valeur reste vide. Pour une station de GHCN daily, un mois compte avec au plus 10 jours manquants, une année a besoin des 12 mois, et une année qui ne respecte pas les règles est une lacune.

### Quelle température les bandes de GHCN daily utilisent-elles ?

La température d'un jour est le milieu de son maximum et de son minimum, et non une moyenne sur 24 heures, et elle est utilisée pour chaque jour de l'enregistrement : pour les écarts, une méthode constante compte plus que l'exactitude de chaque jour, car un biais constant s'annule par rapport à la référence propre de la station, alors qu'un changement de méthode apparaîtrait comme un faux saut. Seule une station sans aucun jour ayant les deux valeurs utilise la moyenne quotidienne (TAVG).

### Puis-je montrer les bandes d'une station dans un README ou sur une page web ?

Oui, sous forme d'image : `/stripes.svg?station=02290`. Voir [Intégration](/docs/web-app/embedding#climate-stripes-as-an-image). Sur la page, « Copier l'adresse de l'image », dans le menu « Télécharger l'image » sous les bandes, copie l’adresse de l’image.

### Comment les couleurs sont-elles choisies ?

La moyenne de 1971–2000 est le centre de l'échelle, qui couvre ±2,6 écarts types (calculés sur 1901–2000) en 16 couleurs, une pour chaque 0,325 écart type (méthode d'Ed Hawkins). Si une station a trop peu d'années dans l'une de ces périodes, sa moyenne ou sa dispersion est prise à la place sur toute sa série, ce que dit la ligne sous le graphique. Les couleurs sont calculées sur toute la série de la station et non sur les années affichées : une année garde donc sa couleur, quelles que soient les années affichées. Dans le tableau, la classe nomme en cinq groupes les 16 couleurs de l'échelle, une par 0,325 écart type, de beaucoup plus frais à beaucoup plus chaud (pour les précipitations, de beaucoup plus sec à beaucoup plus humide). L'écart est la distance à la moyenne, dans l'unité de la valeur.

### Que montrent les barres et le tableau ?

Les barres dessinent les mêmes années en barres : la hauteur de chacune est l'écart de l'année à la moyenne de la période de référence, dans la couleur de sa bande. Barres avec échelle ajoute un axe pour cet écart, dans l'unité des valeurs, et un axe des années. Tableau énumère chaque année avec sa valeur, son écart et sa classe, et peut être enregistré en fichier CSV.
