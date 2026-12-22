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
Git pour une même référence et une même version du générateur.
À la première création, la référence est l’heure UTC courante à la minute.
`--anchor-date AAAA-MM-JJ` impose une date à 06 h UTC. Les appels suivants
reprennent la référence enregistrée dans le dépôt fictif. Les dépôts de
la 0.3.0 conservent leur calendrier. Le nouveau générateur positionne
le dernier changement neuf heures avant la référence et privilégie des
agents différents selon le quart de la journée à Kinshasa.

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

### Enrichissements 0.3.0

Un second générateur à graine fixe (`EXTRA_SEED`) enrichit les contenus
sans modifier la séquence principale (volumes et scénarios inchangés) :

- syntaxes de secrets supplémentaires (`enable secret 5`,
  `tacacs-server … key 7`) pour tester le masquage ;
- sous-interfaces de services clients (`CLIENT-ALPHA-MINES REF-C12345`…)
  pour la recherche par client ;
- changements de débit (`bandwidth`), mises hors service / remises en
  service d'interfaces, nouveaux services clients, changements de
  description et renommages de VLAN, en plus des ajouts et suppressions
  de VLAN et d'ACL existants.

Après la synchronisation, `seed_demo` crée une **activité fictive**
(`integrations/demo/activity.py`), désactivable par `--no-activity` :

- 2 sources de journalisation fictives et actives : « TACACS+
  (démonstration) » et « Syslog (démonstration) » ;
- 6 agents fictifs (« Agent démo Alpha » … « Agent démo Foxtrot »),
  avec comptes réseau personnels `demo.alpha` … et zones de prédilection ;
- pour chaque changement, des événements d'accès déterministes :
  commande avec identifiant lié au commit et au fichier (preuve fictive),
  session seule (corrélée), deux comptes (à vérifier), aucun événement
  (non identifiée), tentatives échouées ;
- des justifications fictives (tickets `DEMO-CHG-xxxx`) dans tous les
  statuts (en attente, validé, rejeté, hors fenêtre, non applicable),
  environ un tiers des changements restant « à justifier » ;
- une fenêtre de maintenance « Maintenance nocturne (démonstration) »
  (22:00–05:00).

Toutes ces lignes portent `is_demo=True`. L'activité est reproductible
(graines dérivées du hash du commit et du chemin) et idempotente
(identifiants externes déterministes). **Les connexions au portail ne
sont jamais simulées** : le journal d'audit ne contient que des
événements réels.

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

Le tableau de bord compte 228 équipements actifs, soit les 227 équipements
NetBox et un nœud non référencé. Sur 39 nœuds Oxidized, 38 ont une
association active. Le dernier résultat est connu pour les 39, dont 37
réussites (94,87 %). Le filtre de périmètre ne retient que les
associations actives. Les dates sont fixes, donc les cartes 24 h et
7 jours peuvent valoir zéro. Choisir « Tout l’historique » pour explorer
le jeu complet.

Statuts : 34 succès, 2 échecs, 2 correspondances à vérifier,
189 non supervisés, 1 non référencé.
Anomalies ouvertes (9) : nom en doublon, association par nom normalisé,
association par nom et IP, IP seule, non référencé, 2 équipements sans
configuration, 2 historiques orphelins.

Activité fictive (premier import) : environ 718 événements d'accès,
272 attributions et 213 justifications ; 0 création à l'exécution
suivante.

### Renouvellement explicite

Uniquement après autorisation de remplacement, en développement local,
avec DEMO_MODE activé et sans intégrations réelles, lancer la commande
ci-dessous et saisir `RENOUVELER`. Sans confirmation, le traitement s’arrête.
La commande accepte une date fixe en complément de `--reset`.

```bash
docker compose -f docker-compose.dev.yml --env-file .env.local \
    exec web python manage.py seed_demo --reset
```

Les anciennes versions deviennent inaccessibles (historique réécrit,
anomalie `history_rewritten`) mais restent conservées en base.

## Réinitialiser les données de démonstration

Les données de démonstration vivent dans la base locale. Pour repartir
de zéro, réinitialiser la base locale (opération destructive, base
locale uniquement, voir [development.md](development.md)) puis supprimer
`backend/var/demo/`.
