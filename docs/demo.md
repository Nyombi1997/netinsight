# Mode démonstration (local)

Le mode démonstration alimente le portail local avec des données
**entièrement fictives**, sans aucun accès réseau ni service de
production, en passant par les **mêmes services métier** que les données
réelles :

- les clients NetBox et Oxidized réels sont utilisés ; seule la couche
  HTTP est remplacée par un transport local (`integrations/demo/transport.py`)
  qui sert des réponses au format des API et refuse toute autre URL ;
- un **véritable dépôt Git bare** de démonstration est construit avec
  `git fast-import`, puis lu par le connecteur Git réel ;
- l'import, le rapprochement, la consolidation, les anomalies et les
  rapports sont ceux de la production.

## Utilisation

```bash
./scripts/dev.sh             # environnement local démarré, migrations appliquées
./scripts/demo.sh            # seed_demo : dépôt fictif + synchronisation
./scripts/demo.sh --sync     # seconde synchronisation (sync_network)
./scripts/demo.sh --dry-run  # simulation sans écriture
./scripts/demo.sh --reset    # reconstruire le dépôt fictif s'il diffère
```

Équivalent direct :

```bash
docker compose -f docker-compose.dev.yml --env-file .env.local \
    exec web python manage.py seed_demo [--anchor-date AAAA-MM-JJ] [--reset] [--no-sync]
```

Puis consulter les données dans http://127.0.0.1:8095/admin/ (compte créé
avec `createsuperuser`, voir [development.md](development.md)).

En mode démonstration (`DEMO_MODE=true`), `sync_network` et
`sync_scheduler` utilisent automatiquement les sources fictives.

## Protections

`seed_demo` (et toute synchronisation en mode démonstration) est refusé si :

- `APP_ENV` vaut `production` (valeur imposée dans `docker-compose.yml`,
  et valeur par défaut si la variable est absente) ;
- `DEMO_MODE` n'est pas activé (imposé à `false` en production) ;
- `NETBOX_URL`, `OXIDIZED_URL` ou `OXIDIZED_GIT_PATH` est renseigné ;
- la base contient déjà des données issues de sources réelles.

À l'inverse, une synchronisation réelle est refusée si la base contient
des données de démonstration (réinitialiser la base locale avant).

Le dépôt fictif n'est créé que dans `DEMO_GIT_PATH`
(défaut : `backend/var/demo/configs.git`, exclu de Git et de l'image
Docker) et n'est jamais remplacé s'il ne porte pas le marqueur de
démonstration.

## Contenu du jeu de données

Généré par `integrations/demo/dataset.py` avec une graine fixe : deux
exécutions produisent exactement les mêmes données et les mêmes hashes
Git. Date d'ancrage par défaut : 15/12/2026 (`--anchor-date` pour la
changer, puis `--reset`).

| Élément | Volume |
|---|---|
| Régions / sites | 6 / 73 (`SITE-ATL-01`…) |
| Constructeurs / modèles | 4 / 8 (Acme Networks, Globex Systems, Initech Routing, Umbrella Optical) |
| Équipements NetBox | 227 (39 avec IP principale, 188 sans) |
| Nom en doublon | 1 (deux équipements, départagés par l'IP) |
| Nœuds Oxidized | 39 : 37 succès, 2 échecs `no_connection` |
| Fichiers Git présents | 39 à la racine : 37 rattachés, 2 historiques orphelins |
| Nœuds sans fichier | 2 (les deux échecs) |
| Commits | 290 sur environ six mois (dont commit initial de 20 fichiers, commits multi-fichiers, 3 renommages, 1 suppression) |

Scénarios de rapprochement couverts : 35 associations par nom exact,
1 par nom normalisé (nom en majuscules dans Oxidized), 1 par nom et IP
(nom en doublon), 1 IP seule à valider manuellement, 1 nœud absent de
NetBox (équipement non référencé), 1 équipement avec IP principale non
supervisé.

Données exclusivement fictives : noms inventés, adresses IP réservées à
la documentation (RFC 5737 : `192.0.2.0/24`, `198.51.100.0/24`,
`203.0.113.0/24`), domaines `.invalid`, configurations synthétiques. Les
pseudo-secrets (`DEMO-NOT-A-SECRET`, valeur témoin dans `vars`) servent à
vérifier qu'aucun contenu ni secret n'atteint la base.

## Résultat attendu

Premier import :

```
Étape         Statut         Analysés   Créés  Modifiés  Inchangés  Anomalies
NetBox        Réussie             227     227         0          0          1
Oxidized      Réussie              39      39         0          0          0
Git           Réussie             290     397         0          0          0
Rapprochement Réussie              39      40        39        189          8
```

(Git : 43 fichiers suivis, dont 3 anciens noms, + 354 versions ;
rapprochement : 39 correspondances + 1 équipement non référencé.)

Seconde synchronisation : 0 création, 0 modification.

Statuts : 34 succès, 2 échecs, 2 correspondances à vérifier,
189 non supervisés, 1 non référencé.
Anomalies ouvertes (9) : nom en doublon, association par nom normalisé,
association par nom et IP, IP seule, non référencé, 2 équipements sans
configuration, 2 historiques orphelins.

## Réinitialiser les données de démonstration

Les données de démonstration vivent dans la base locale. Pour repartir
de zéro, réinitialiser la base locale (opération destructive, base
locale uniquement, voir [development.md](development.md)) puis supprimer
`backend/var/demo/`.
