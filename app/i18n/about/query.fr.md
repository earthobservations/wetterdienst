La page Requête exécute du SQL sur les données de tous les fournisseurs, dans ton navigateur, avec DuckDB. Écris un `SELECT` sur des tables nommées `wetterdienst`, puis le fournisseur, le réseau et la table : `wetterdienst.dwd.observation.stations` sont les stations d'un réseau, et `wetterdienst.dwd.observation.daily.climate_summary` est un jeu de données avec une colonne pour chaque paramètre. Ajoute `.long` pour une ligne par valeur, avec ses indicateurs de qualité. Les heures sont en UTC.

La page lit dans la requête quelles stations, quels paramètres et quelles dates elle nomme, demande exactement cela au serveur avec les mêmes requêtes que l'Explorateur, et exécute le reste (jointures, regroupements, calculs) dans le navigateur. Le résultat est un tableau, un graphique ou les statistiques de ses colonnes, et se télécharge en CSV.

## Exemple

La température moyenne de chaque année de 1995 à 2024 à Hamburg-Fuhlsbüttel et à Potsdam (le premier des exemples de la page, que tu peux [ouvrir sur la page](/query)) :

```sql
SELECT year(w.timestamp) AS year, s.name,
       round(avg(w.temperature_air_mean_2m), 2) AS mean_temp
FROM wetterdienst.dwd.observation.daily.climate_summary w
JOIN wetterdienst.dwd.observation.stations s USING (station_id)
WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam')
  AND w.timestamp BETWEEN '1995-01-01' AND '2024-12-31'
GROUP BY ALL
ORDER BY year, s.name
```

## Questions

### Pourquoi ma requête est-elle refusée ?

Une requête doit dire quelles stations elle veut, par leur identifiant, leur nom, leur région ou un rectangle de positions, et, pour les observations, une fenêtre de temps. On ne demande jamais tout au serveur, et rien n'est coupé en silence.

### Mon SQL est-il envoyé au serveur ?

Non. Seules les requêtes du plan sont envoyées : quelles stations, quels paramètres et quelles dates la requête nomme.

### Que ne peut pas faire la requête ?

DuckDB ne charge aucune extension et ne lit aucun fichier ni aucune adresse : il n'y a donc ni Parquet ni fuseau horaire.

### Que montre le plan sous l'éditeur ?

Le plan sous l'éditeur montre ce qui est demandé au serveur et ce que le navigateur fait lui-même. Seuls les paramètres que la requête nomme comme colonnes sont demandés.
