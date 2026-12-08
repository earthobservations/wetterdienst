Les bandes climatiques, aussi appelées bandes du réchauffement, montrent comment le climat d'une station a changé. Chaque bande est une année : pour la température, bleue pour une année plus fraîche que la référence et rouge pour une plus chaude ; pour les précipitations, brune pour une année plus sèche et bleu-vert pour une plus humide. L'outil les dessine pour la température ou pour les précipitations des années d'une station du service météorologique allemand (DWD), et dans le monde entier pour les stations de GHCN daily de NOAA, dont il construit les années à partir des valeurs quotidiennes selon les règles de l'OMM.

Les couleurs suivent la méthode d'Ed Hawkins : la moyenne de 1971 à 2000 est le centre de l'échelle, qui s'étend sur 2,6 écarts types (calculés de 1901 à 2000) de chaque côté en 16 couleurs. Elles sont calculées à partir de tout le relevé de la station, de sorte qu'une année garde sa couleur quelles que soient les années affichées. En plus des bandes, la page dessine des barres et un tableau de chaque année avec sa valeur, son anomalie et sa classe.

## Exemple

Le relevé de Hohenpeißenberg (station DWD 02290) remonte à 1781 : [ses bandes depuis 1781](/stripes?station=02290&start_year=1781) vont jusqu'à la dernière année complète.

## Questions

### Pourquoi une année est-elle vide ?

Une année sans valeur reste vide. Pour une station de GHCN daily, un mois compte avec au plus 10 jours manquants, une année a besoin des 12 mois, et une année qui ne respecte pas les règles est une lacune.

### Quelle température les bandes de GHCN daily utilisent-elles ?

Le milieu du maximum et du minimum de chaque jour, pour chaque jour du relevé, afin que les anomalies ne changent pas avec la méthode. Une station sans aucun jour ayant les deux valeurs utilise la moyenne quotidienne (TAVG).

### Puis-je montrer les bandes d'une station dans un README ou sur une page web ?

Oui, sous forme d'image : `/stripes.svg?station=02290`. Voir [Intégration](/docs/web-app/embedding#climate-stripes-as-an-image).
