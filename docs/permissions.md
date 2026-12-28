# Matrice des droits du portail 0.3.3

Les groupes et les permissions unitaires sont définis dans
`backend/accounts/roles.py`. Le tableau décrit les groupes standard.
Django additionne les droits des groupes et les permissions individuelles.
Le compte technique superutilisateur est hors périmètre géographique.
Il passe par le même masquage que les autres utilisateurs.

| Fonction ou opération | Lecteur | Ingénieur | Administrateur |
|---|:---:|:---:|:---:|
| Tableau de bord et JSON, notifications, statistiques | Oui | Oui | Oui |
| Inventaire, zones, états des sauvegardes, anomalies, recherche d’équipements | Oui | Oui | Oui |
| Chronologie et journal des changements, métadonnées | Oui | Oui | Oui |
| Configuration actuelle et versions masquées | Non | Oui | Oui |
| Services clients (liste globale et onglet de la fiche équipement) | Non | Oui | Oui |
| Comparaison côte à côte, unifiée et résumé | Non | Oui | Oui |
| Recherche POST dans les configurations masquées | Non | Oui | Oui |
| CSV des équipements et des changements | Non | Oui | Oui |
| Dernier compte Junos, nom suggéré, détail et filtre nominatif | Non | Oui | Oui |
| Niveau d’attribution sans identité | Oui | Oui | Oui |
| Intervenants, connexions réseau et exécutions de synchronisation | Non | Oui | Oui |
| Justification selon l’état du changement | Non | Oui | Oui |
| Validation ou rejet hors auto-validation | Non | Non | Oui |
| Gestion des fenêtres, paramètres, comptes et profils du portail | Non | Non | Oui |
| Audit du portail et activité des comptes | Non | Non | Oui |
| Son profil et son mot de passe | Oui | Oui | Oui |
| Configuration brute, export brut ou sauvegarde forcée | Non | Non | Non |

La consultation de métadonnées relève de `view_configversion`.
Le contenu, la comparaison et la recherche demandent respectivement
`view_config_content`, `compare_versions` et `search_config`.
La liste des changements exportée exige aussi `export_devices` et
`view_changeattribution`. Le masquage précède le calcul du diff.

Les sites et régions autorisés s’additionnent. Deux listes vides ouvrent
tout le parc. Les vues filtrent les équipements, versions, comparaisons,
résultats et exports associés. Un refus de permission donne 403.
Un objet hors périmètre ou une version d’un autre équipement donne 404.
Les référentiels communs, journaux administratifs et exécutions globales
ne constituent pas des espaces cloisonnés par client.

Les droits sont relus à la requête suivante. La désactivation par sauvegarde
du compte expire ses sessions. Éviter les mises à jour SQL ou en masse
qui contournent les signaux. Les comptes du portail ne reçoivent pas le
statut staff par simple appartenance au groupe Administrateur. Réserver
Django Admin aux comptes techniques contrôlés séparément.

Accès public limité aux points nécessaires à la connexion, aux ressources
statiques et aux sondes. Les URL directes sont contrôlées côté serveur.
Tests de référence dans accounts, audit, configurations, core, dashboard et devices.

## Capacités v0.5.0

Le droit devices.view_device ouvre la synthèse et son actualisation. Le périmètre des équipements autorisés est appliqué avant restitution. Aucun droit de la liste suivante n’est ajouté automatiquement aux trois profils. Les superutilisateurs conservent le comportement Django. Affecter les permissions individuelles ou un groupe supplémentaire dédié, les groupes standard étant reconstruits par init_roles.

| Permission | Accès |
| --- | --- |
| capacities.details | Lignes techniques, mouvements, alertes et résumés selon les autres permissions applicables |
| capacities.identities | En plus de details, clients, identifiants, services et fiche filtrée |
| capacities.export | Séries et regroupements autorisés, lignes détaillées avec details seulement |
| capacities.validate | Validation des associations dans l’administration avec identities, accès staff et périmètre global |
| capacities.rules | Règles dans l’administration avec accès staff et périmètre global |

Les intervenants nécessitent audit.view_operator. Les références de ticket et le statut de justification nécessitent audit.view_changereview. Les droits de configuration et de comparaison restent indépendants. Les validations, changements de règles et exports passent par le journal du portail. Le formulaire d’administration conserve CSRF. Les rapports n’incluent ni contenu brut ni justification libre. Réserver les détails techniques aux personnes habilitées, les noms des interfaces et politiques pouvant eux-mêmes porter une référence client.
