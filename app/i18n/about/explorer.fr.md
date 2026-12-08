L'Explorateur trouve des stations météo sur une carte et lit leurs observations, sans écrire de code. Choisis un fournisseur et un réseau, puis une résolution, un jeu de données et des paramètres, puis sélectionne des stations sur la carte. Une visionneuse de données montre le résultat sous forme de tableau et de graphique et le télécharge en CSV, JSON ou GeoJSON. En dessous, les détails des valeurs donnent le nombre, le minimum, le maximum, la moyenne et la somme de chaque paramètre pour chaque station choisie.

Il a trois modes. **Station** lit les mesures des stations que tu sélectionnes. **Interpolation** estime les valeurs d'un point à partir des stations qui l'entourent. **Synthèse** prend, à chaque horodatage, la station la plus proche qui a une valeur.

## Exemple

Zinnwald-Georgenfeld (station 05779) a mesuré la pluie de la crue d'août 2002. [Ouvre ses précipitations quotidiennes du 11 au 13 août 2002](/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=precipitation_amount&mode=station&stations=05779&startDate=2002-08-11&endDate=2002-08-13) : 67,9 mm, 312,0 mm et 26,3 mm.

## Questions

### Quelle est la différence entre Interpolation et Synthèse ?

Interpolation estime les valeurs d'un point à partir des stations qui l'entourent. Synthèse prend la station la plus proche qui a une valeur à chaque horodatage. Chacune donne une série pour le point, pas une pour chaque station. Voir [Interpolation et Synthèse](/docs/usage/interpolation).

### Y a-t-il une limite à ce que je peux lire ?

L'Explorateur est tenu aux limites de la REST API : une réponse compte au plus 500 000 lignes par défaut, et un téléchargement CSV en diffuse jusqu'à 10 000 000. Quand une sélection est plus grande, l'Explorateur commence par la fenêtre la plus récente qui tient et le dit ; les dates que tu saisis sont conservées. Voir [Grandes sélections](/docs/web-app/explorer#large-selections).

### Convertit-il les unités ?

Il suit les unités que tu définis dans les [Réglages](/docs/web-app/search-and-settings#settings-and-units).

### Y a-t-il des conseils d'utilisation ?

Bascule entre les modes et sélectionne des stations sur la carte ou saisis un emplacement manuel pour l'interpolation/la synthèse. Indique une plage de dates lorsque c'est requis (interpolation, synthèse ou données à haute résolution). Les résolutions à haute fréquence (1/5/10 minutes) produisent de nombreuses valeurs — limite la plage de dates pour garder des requêtes raisonnables. Si tu prévois d'exporter, prévisualise la taille du résultat dans la visionneuse de données et réduis les stations/paramètres ou la plage si nécessaire. Utilise les réglages pour contrôler la conversion d'unités, la forme du résultat (long/large) et les options d'interpolation/synthèse. L'interpolation et la synthèse respectent toutes deux la distance des stations proches et les distances par paramètre — ajuste-les dans les Réglages avancés pour de meilleures estimations. Pour des exemples détaillés et leurs équivalents API, consulte la documentation ou la page de l'API REST.
