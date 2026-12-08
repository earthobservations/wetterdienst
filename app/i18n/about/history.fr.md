L'Historique montre ce qui est arrivé à une station météo au cours de sa vie : elle a pu être renommée, changer d'exploitant, être déplacée, voir ses instruments remplacés ou connaître des périodes de données manquantes. Chaque changement est un enregistrement horodaté.

L'historique n'est disponible que pour le réseau d'observation du DWD, le service météorologique allemand. Choisis une résolution et un jeu de données pour filtrer les stations, puis sélectionne une ou plusieurs stations. Cinq sections sont disponibles : nom (noms de la station et de l'exploitant), paramètre (ce qui a été mesuré, au fil du temps), appareil (instruments et méthodes), géographie (position et altitude) et données manquantes (lacunes du relevé).

## Exemple

Hamburg-Fuhlsbüttel est la station DWD 01975 : [ouvre son historique](/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975) pour le résumé climatique quotidien, et lis ses sections une par une.

## Questions

### Pourquoi une station a-t-elle un historique ?

Une station change au cours de sa vie, et l'historique est ce que le fournisseur en publie. C'est là qu'il faut regarder quand une série a un saut que la météo n'explique pas.

### Quelles stations en ont un ?

Seul le réseau d'observation du DWD en publie un aujourd'hui. Une requête pour un autre réseau reçoit la réponse « non implémenté ».

### Puis-je lire les mêmes données depuis du code ?

Oui. La page les demande à la REST API, avec `GET /api/history` ; voir [Historique d'une station](/docs/usage/station_history).
