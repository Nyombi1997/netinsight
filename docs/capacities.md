# Utiliser le module Capacités

Ouvrir **Capacités** depuis le menu. La page couvre par défaut les trente derniers jours civils de Kinshasa. Sélectionner les bornes incluses, l’unité des tableaux et le graphique. La courbe de stock et les graphiques de flux utilisent les heures, jours, semaines, mois, trimestres ou années. Les répartitions géographiques présentent le dernier état à la fin de la période.

Les indicateurs ouvrent les lignes correspondantes pour les comptes habilités. « Filtres et colonnes » permet de sélectionner les champs, le rapport et les critères. La recherche partielle porte sur le nom de l’équipement et l’interface, ainsi que le client et le service si autorisés. Les filtres nominatifs sont exacts. Le filtre intervenant s’applique aux mouvements confirmés. Les stocks restent ceux du périmètre sélectionné.

Sélectionner le graphique Régions puis suivre les liens du tableau vers les sites, équipements et clients. Le lien client ouvre sa fiche filtrée avec les indicateurs, la courbe, les dernières observations et le journal. Pour voir tout l’historique, avancer la date de début jusqu’au premier import Git. Le tableau paginé propose 25, 50, 100 et 200 lignes. La synthèse des groupes affiche les 100 premiers, la fiche client les 50 observations les plus récentes. Choisir Stock pour consulter tous les services confirmés.

Les exports CSV et Excel distinguent série, groupes complets et rapport détaillé. Ils respectent les critères et couvrent toutes les pages. Pour un rapport mensuel, sélectionner les dates limites du mois. Les fichiers contiennent du texte protégé contre l’interprétation en formules. La colonne justification affiche le statut. Le texte libre doit être consulté dans le circuit d’audit autorisé.

## Paramétrage

Dans l’administration Django, ouvrir Capacities. Définir une règle par préfixe exact de description si la convention est connue. Exemple fictif avec le préfixe CLIENT- et la description CLIENT-ALPHA, le candidat est ALPHA. Aucune fusion automatique. Les préfixes concurrents doivent être corrigés. Les seuils en bps et en pourcentage, les contrôles de ticket, de justification, d’attribution et de fenêtre sont optionnels. La fenêtre s’applique à l’heure Git à défaut de preuve plus précise et ne démontre pas l’heure de l’intervention.

Valider ensuite une correspondance par interface et période. Indiquer le client, son nom, l’identifiant global du service, le type commercial, la technologie et la zone client si connus. La catégorie est libre pour permettre une nomenclature locale, par exemple Internet, MPLS, IP Transit, International, National, Liaison intersite, L2VPN, L3VPN, Transport, Infrastructure interne, Autre et Non identifié.

Pour un service à deux extrémités ou redondant, valider une seule extrémité de référence et classer les autres en secours ou membre. Lors d’une migration, faire coïncider la fin exclusive de la première association et le début de la suivante, avec le même identifiant global. Ne cocher la résiliation qu’après confirmation indépendante. Les validations restent en place lors du recalcul.

## Analyse

Exécuter depuis le conteneur applicatif local à la racine Django, après contrôle de la migration. La simulation lit le dépôt configuré via le lecteur du portail. Ne jamais pointer le développement vers un dépôt de production.

```sh
python manage.py migrate capacities --plan
python manage.py migrate capacities
python manage.py backfill_capacities --dry-run
python manage.py backfill_capacities --device PE1 --batch 50
python manage.py backfill_capacities
python manage.py backfill_capacities --rebuild --dry-run
python manage.py backfill_capacities --rebuild
```

Une exécution ordinaire reprend les versions manquantes. Après modification d’une correspondance, d’un seuil ou du parseur, relancer avec --rebuild sur le parc complet. La commande ciblée ne rejoue pas l’historique des autres équipements. Le module ne déclenche aucune collecte. Le contrat Python Monitoring réserve les futures mesures à une source autorisée. Aucun connecteur de trafic n’est installé.

Voir les [formats](capacity-parsers.md), les [calculs](capacity-calculations.md) et les [limites de validation](rapport-0.5.0.md).
