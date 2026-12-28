# Synchronisation NetBox / Oxidized / Git

Le moteur de synchronisation alimente la base du portail à partir de
trois sources, toutes lues **en lecture seule** :

| Source | Accès | Apporte |
|---|---|---|
| NetBox | `GET /api/dcim/sites/`, `GET /api/dcim/devices/` (jeton Bearer) | Métadonnées : nom, site, région, constructeur, modèle, rôle, plateforme, série, statut, IP principale |
| Oxidized | `GET /nodes.json` | Sources de collecte : IP de collecte, modèle Oxidized, dernière tentative, résultat, durée |
| Git Oxidized | Commandes Git sans shell sur le dépôt bare | Historique : commits, fichiers, dates, lignes ajoutées et supprimées |

Le code est dans `backend/integrations/services/` :

| Module | Rôle |
|---|---|
| `netbox.py` | Client NetBox paginé et import des sites / équipements |
| `oxidized.py` | Client Oxidized et import des collectes |
| `gitrepo.py` | Lecture sécurisée du dépôt Git (métadonnées uniquement) |
| `git_import.py` | Import initial et incrémental de l'historique |
| `matching.py` | Rapprochement des sources (indépendant des connecteurs) |
| `consolidation.py` | Agrégats Git, présence, statut de collecte, statut métier, statistiques |
| `sync.py` | Orchestration, verrou, transactions, rapport |
| `runtime.py` | Choix des connecteurs : réels ou démonstration |

## Commandes

```bash
python manage.py sync_network                     # toutes les sources
python manage.py sync_network --dry-run           # simulation, aucune écriture
python manage.py sync_network --source netbox     # une source (option répétable)
python manage.py sync_network --source git --full # réimport complet de l'historique Git
python manage.py sync_scheduler                   # boucle à échéances indépendantes
python manage.py sync_scheduler --once            # une seule itération
```

En local, préfixer par
`docker compose -f docker-compose.dev.yml --env-file .env.local exec web`
ou utiliser `./scripts/demo.sh --sync` / `--dry-run`.

Codes de sortie de `sync_network` : `0` réussite, `1` synchronisation
partielle ou en échec, `3` une autre synchronisation est en cours.

Le rapprochement et la consolidation s'exécutent à chaque fois, même
avec `--source`, sur les dernières données valides des autres sources.

## Déroulement

1. **Verrou** : verrou consultatif PostgreSQL (`pg_try_advisory_lock`).
   Si une synchronisation est déjà en cours (manuelle ou planifiée, dans
   n'importe quel conteneur), la nouvelle est ignorée. Le verrou est
   libéré par PostgreSQL si le processus s'arrête brutalement.
2. **Reprise** : une exécution restée « en cours » (arrêt brutal) est
   marquée « interrompue ».
3. **Étapes** dans l'ordre NetBox → Oxidized → Git → Rapprochement.
   Chaque étape a sa propre transaction : une erreur annule uniquement
   l'étape concernée, les autres continuent (statut « partielle »).
   Git est importé par lots de 200 commits, chaque lot validé fait avancer
   le curseur : une interruption reprend au dernier lot validé.
4. **Rapport** : enregistré dans `SyncRun` / `SyncStep` et affiché.

### Dry-run

Toute la synchronisation s'exécute dans une transaction annulée à la fin :
les compteurs sont exacts mais **aucune écriture n'est conservée**, pas
même l'exécution elle-même. Seul effet visible : les séquences
PostgreSQL (identifiants) avancent, ce qui est sans conséquence.

### Rapport d'exécution

Pour chaque exécution réelle : début, fin, durée, sources, statut et,
par étape, éléments analysés, créés, modifiés, inchangés, anomalies et
erreur nettoyée. Consultable dans Django Admin
(*Intégrations > Exécutions de synchronisation*).

Comptage : une simple mise à jour de la date de dernière observation
n'est pas une modification. Deux synchronisations successives sans
changement des sources donnent donc 0 création et 0 modification.

## Protection des données

| Risque | Protection |
|---|---|
| Source indisponible | L'étape échoue, rien n'est modifié ; anomalie « Source indisponible » ; dernières données conservées |
| Pagination interrompue | Toute erreur sur une page annule la lecture entière : aucune donnée partielle n'est importée |
| Réponse incomplète (`count` ≠ objets reçus) | Import des objets reçus, **aucun archivage**, anomalie |
| Réponse vide | Jamais d'archivage |
| Disparition massive | Au-delà de `SYNC_MAX_REMOVAL_RATIO` (20 %) des objets présents, rien n'est archivé ; anomalie bloquante |
| Suppression | Aucun objet n'est jamais supprimé : un équipement absent de NetBox est **archivé** (`in_netbox = False`), un nœud absent d'Oxidized est marqué absent ; les historiques sont conservés |

## Connecteur NetBox

- En-tête `Authorization: Bearer <NETBOX_TOKEN>`, délais `(10 s, NETBOX_TIMEOUT)`,
  2 nouvelles tentatives sur 502/503/504.
- Pagination complète (`limit`/`offset`, lien `next`), protection contre
  les boucles, dédoublonnage par identifiant.
- **Le jeton ne quitte jamais le domaine configuré** : les redirections ne
  sont jamais suivies (erreur explicite) ; les liens `next` sont
  reconstruits sur l'origine de `NETBOX_URL` (seuls le chemin, qui doit
  rester sous `/api/`, et les paramètres sont repris).
- `NETBOX_URL` contenant des identifiants est refusé.
- `config_context` est exclu de la requête ; seuls les champs utiles sont
  conservés. Champs absents ou `null` tolérés (anomalie « données
  incomplètes » si l'identifiant ou le nom manque). Compatible avec
  `role` (NetBox 4) et `device_role` (versions antérieures).
- Les messages d'erreur ne contiennent ni le jeton ni le corps des réponses.

## Connecteur Oxidized

- Seuls `name`, `full_name`, `ip`, `group`, `model`, `last`, `status`, `time`
  sont lus. **`vars` est écarté dès la réception** : jamais enregistré,
  jamais journalisé. `mtime` est ignoré (souvent `unknown`).
- Dates converties en UTC (`2026-12-18 12:58:34 UTC`, ISO 8601).
- Statuts : `success` → succès ; `no_connection`, `timeout`, `fail`… → échec ;
  `never` ou absence de `last` → en attente ; tout autre statut → « statut
  inconnu » avec anomalie.
- Une tentative est enregistrée une seule fois (unicité nœud + date de
  début) : observer plusieurs fois la même collecte ne crée pas de doublon.
- **La dernière réussite connue n'est jamais remplacée par un échec.** Une
  tentative plus ancienne que la dernière connue ne modifie pas l'état.
- La « dernière sauvegarde réussie connue » provient uniquement des
  observations Oxidized du portail : avant la première synchronisation,
  elle est inconnue pour un nœud en échec.

## Connecteur Git

- Commandes : `rev-parse`, `log`, `rev-list`, `diff-tree --numstat`,
  `ls-tree`, `merge-base`, `cat-file -e`. Aucune commande d'écriture
  (`checkout`, `reset`, `fetch`, `push`, `gc`…).
- Exécution sans shell, configuration système et globale ignorées,
  `core.hooksPath`, `core.fsmonitor`, textconv et diff externes
  désactivés, `safe.directory` limité au dépôt (montage d'un autre
  propriétaire). Le contenu des fichiers n'est jamais lu.
- Métadonnées extraites : hash complet, chemin, date du commit (UTC),
  lignes ajoutées et supprimées, version précédente.
- Un commit peut concerner plusieurs fichiers (une version par fichier).
- **Premier import** : tous les commits depuis la racine (le commit
  initial est traité comme un ajout de tous ses fichiers).
- **Incrémental** : commits postérieurs au curseur (`SourceState.cursor`).
- **Historique réécrit ou référence indisponible** : si le curseur n'est
  plus un ancêtre de la tête, anomalie puis réimport complet ; les
  commits disparus sont marqués « inaccessibles », jamais supprimés. Si
  la référence elle-même est introuvable, l'étape échoue sans rien modifier.
- **Renommages** : détectés par Git (`-M`). Le fichier de destination est
  relié au fichier d'origine (`renamed_from`) : l'historique d'un
  équipement renommé reste complet.
- **Suppressions** : le fichier est marqué absent (`deleted_at`), son
  historique est conservé ; recréé, il reprend le même historique.
- **Chemins invalides** (absolus, `..`, `.git/`, caractères de contrôle,
  > 500 caractères) : ignorés avec anomalie.
- La présence des fichiers est recalculée à partir de la révision courante.
- Aucun doublon : un commit déjà importé n'est jamais retraité.

## Règles de rapprochement

Le rapprochement ne contacte aucune source. Il compare les nœuds
Oxidized présents aux équipements NetBox présents (non archivés).
Le nom n'est jamais utilisé seul comme identifiant unique : l'identité
stable d'un équipement est son identifiant NetBox.

Nom normalisé : minuscules, espaces et `_` remplacés par `-`, points et
tirets de bord retirés (`RTR_01` → `rtr-01`).

| Situation | Résultat | Association |
|---|---|---|
| Nom exact unique, sans conflit d'IP | Association automatique | Oui |
| Nom normalisé unique, sans conflit d'IP | Association contrôlée + anomalie (information) | Oui |
| Nom en doublon, une seule IP principale égale à l'IP de collecte | Association par nom et IP + anomalie | Oui, statut « à vérifier » |
| Nom en doublon sans départage | Correspondance ambiguë + anomalie, candidats conservés | **Non** |
| IP identique, nom différent | Validation manuelle nécessaire + anomalie | **Non** |
| Le nom désigne un équipement, l'IP un autre | Conflit + anomalie | **Non** |
| Équipement déjà revendiqué par une autre source | Conflit (l'association existante est conservée) | **Non** pour la nouvelle |
| Équipement renommé dans NetBox, ancienne association | Association conservée (identifiant NetBox stable) + anomalie « renommage à vérifier » | Oui |
| Aucun candidat | Équipement « non référencé » créé séparément (`source_key`) | Oui, à cet équipement séparé |
| Décision manuelle (`is_manual`) | Jamais modifiée | — |

Garanties :

- une source est associée à au plus un équipement (`OneToOne`) ;
- un équipement est associé à au plus **une source active** (contrainte
  d'unicité partielle en base) : aucun historique ne peut être attribué à
  plusieurs équipements, ni un équipement ambigu recevoir silencieusement
  un historique ;
- l'IP de collecte peut différer de l'IP principale (188 équipements sur
  227 n'ont pas d'IP principale dans le relevé de production) : seule une
  IP appartenant à **un autre** équipement crée un conflit ;
- si un équipement non référencé apparaît ensuite dans NetBox, la source
  lui est associée et l'équipement séparé est archivé.

### Fichiers Git ↔ nœuds Oxidized

Un fichier correspond au nœud dont le nom complet (`group/name`) est égal
à son chemin, ou dont le nom est égal au chemin pour un fichier à la
racine. Plusieurs candidats : aucun rattachement (anomalie). Un fichier
présent sans nœud actif est un **historique orphelin** (conservé, rattaché
au nœud retiré s'il existe). Un nœud présent sans fichier produit
l'anomalie « équipement sans configuration » (uniquement si Git a déjà été
synchronisé avec succès).

## Statuts

Trois dimensions sont distinguées sur chaque équipement :

1. **Présence** : `in_netbox`, `in_oxidized`, `in_git`, dates de première
   et dernière observation, date d'archivage.
2. **Statut de collecte** : succès, échec, en attente, statut inconnu,
   aucune collecte.
3. **Rapprochement** : nom exact, nom normalisé, nom et IP, renommage à
   vérifier, manuel, à vérifier, aucune source, absent de NetBox.

Statut métier affiché (premier cas applicable) :

| Statut | Condition |
|---|---|
| Archivé | Absent de NetBox (ou équipement non référencé dont la source a disparu) |
| Correspondance à vérifier | Candidat d'une correspondance ambiguë, en conflit ou à valider, ou associé avec anomalie |
| Non référencé | Connu d'Oxidized uniquement |
| Non supervisé | Présent dans NetBox, aucune source Oxidized active — **jamais compté comme un échec** |
| Succès / Échec / En attente | Statut de la dernière collecte de la source associée (statut inconnu → En attente, avec anomalie) |

## Anomalies

Chaque anomalie a une empreinte unique : elle est mise à jour (compteur
d'occurrences) au lieu d'être dupliquée. Après une étape réussie, les
anomalies de cette étape qui ne sont plus observées sont **résolues**
automatiquement. Une étape en échec ne résout rien. Types principaux :
source indisponible, données incomplètes, retrait massif bloqué, nom ou
IP en doublon, statut inconnu, associations par nom normalisé / nom et IP,
IP seule, conflit, ambiguïté, renommage, non référencé, équipement sans
configuration, historique orphelin, fichier ambigu, chemin invalide,
historique réécrit.

## Secrets

- Aucune configuration brute ni secret en base, dans les journaux ou dans
  les rapports d'erreur (tests automatisés de non-fuite).
- Toutes les erreurs passent par `core.security.sanitize_error` (jetons,
  `Authorization`, identifiants d'URL, `password=`, `secret`, `community`,
  valeurs des variables secrètes configurées) ; le journal `integrations`
  applique le même masquage.
- Le jeton NetBox n'est transmis qu'au service de synchronisation, jamais
  au service web.

## Variables

| Variable | Défaut | Rôle |
|---|---|---|
| `NETBOX_URL`, `NETBOX_TOKEN` | vide | NetBox (vide = étape non exécutée) |
| `NETBOX_TIMEOUT` | 30 | Délai de lecture (s) |
| `NETBOX_VERIFY_SSL` | true | Vérification TLS |
| `NETBOX_PAGE_SIZE` | 200 | Taille des pages (max. 1000) |
| `OXIDIZED_URL`, `OXIDIZED_TIMEOUT`, `OXIDIZED_VERIFY_SSL` | vide, 30, true | Oxidized |
| `OXIDIZED_GIT_PATH` | vide | Chemin du dépôt dans le conteneur |
| `OXIDIZED_GIT_REF` | HEAD | Référence suivie |
| `GIT_COMMAND_TIMEOUT` | 120 | Délai maximum d'une commande Git (s) |
| `SYNC_ENABLED` | false | Active la boucle `sync_scheduler` |
| `SYNC_INTERVAL_MINUTES` | 10 | Repli commun si explicitement présent |
| `NETBOX_SYNC_INTERVAL_SECONDS` | 600 | Métadonnées |
| `OXIDIZED_SYNC_INTERVAL_SECONDS` | 120 | Résultats des collectes |
| `GIT_SYNC_INTERVAL_SECONDS` | 120 | Historique incrémental |
| `SYNC_MAX_REMOVAL_RATIO` | 0.2 | Part maximale d'objets pouvant disparaître en une fois |
| `SYNC_LOG_LEVEL` | INFO | Niveau du journal `integrations` |

## Limites connues

- Aucune interface de validation manuelle des correspondances : une
  décision manuelle se fait aujourd'hui en base (`SourceMatch.is_manual`).
  Prévue avec l'interface graphique.
- Le statut Oxidized n'est connu qu'à chaque synchronisation : les
  tentatives intermédiaires (entre deux lectures de `nodes.json`) ne sont
  pas visibles.
- Les journaux NetBox (changelog) ne sont pas exploités : un renommage
  NetBox est détecté par l'identifiant stable, pas par l'historique NetBox.
- Les statistiques quotidiennes sont regroupées par jour du fuseau
  `Africa/Kinshasa` (dates enregistrées en UTC).
- Validé uniquement sur des données fictives et des simulations : la
  première synchronisation réelle doit commencer par un `--dry-run`.

## Interprétation des dates en 0.3.1

Le tableau de bord lit les agrégats PostgreSQL sans interroger Git.
Une tentative Oxidized, la dernière réussite connue, une détection Git
et l’import du commit correspondent à des événements distincts.
La chronologie est limitée aux observations disponibles. Le renouvellement
de démonstration est décrit dans [demo.md](demo.md). Une synchronisation
ordinaire ne déplace pas la date de référence.

## Réanalyse des attributions

Après migration, sur une installation autorisée avec le dépôt monté en lecture
seule dans le service sync, exécuter depuis la racine du projet, dans cet ordre.
Ces commandes sont destinées à une opération ultérieure et ne démarrent aucun
service dépendant. Le mode démonstration et les bases ayant des synchronisations
fictives sont refusés.

```bash
docker compose --profile sync run --rm --no-deps sync python manage.py backfill_attributions --dry-run
docker compose --profile sync run --rm --no-deps sync python manage.py backfill_attributions --device NOM
docker compose --profile sync run --rm --no-deps sync python manage.py backfill_attributions
```

Le nom exact cible tous les équipements homonymes. Combiner avec `--dry-run`
pour simuler le périmètre. La simulation ne fait aucune écriture. Vérifier
les neuf compteurs et les erreurs avant de poursuivre. Les ajouts en simulation
sont des prévisions. Une nouvelle exécution compte les attributions existantes.
Les erreurs de lecture ou de format sont comptées sans extrait ni nom de compte.

La commande partage le verrou PostgreSQL de la synchronisation. En cas de
concurrence, attendre sa libération. Les versions accessibles, rattachées,
non binaires et non supprimées sont parcourues par lots de 100. Seuls les
systèmes reconnus sont comptés. Chaque version est validée en transaction
indépendante. Après interruption, relancer la même commande. Elle reparcourt
l’historique et conserve les décisions existantes. Une synchronisation Git
réussie suivie d’un rapprochement réussi traite les versions sans observation,
y compris un éventuel retard historique. Les lectures Git en erreur restent
éligibles au prochain passage. Aucun appel réseau supplémentaire.

## Capacités

Après le succès des étapes Git et rapprochement, dans la branche réelle hors démonstration utilisant OXIDIZED_GIT_PATH, le moteur lance l’analyse des versions non traitées. Le budget de 20 secondes est vérifié entre versions. Le lecteur sécurisé existant conserve ses limites propres. Le cycle ne relit pas les scans terminés. Un verrou consultatif PostgreSQL nommé capacities sérialise les analyses. La synchronisation reste disponible si cette étape échoue.

Une erreur de lecture suspend cet équipement pour le reste du passage et laisse les autres progresser. Le prochain passage reprend les versions sans scan. La base conserve le dernier état analysable en cas d’indisponibilité du lecteur. Un fichier binaire, supprimé ou incompréhensible donne un avertissement. Une réécriture Git, un import ancien ou une modification des validations exige une reconstruction complète pour réaligner les mouvements.

Le navigateur ne déclenche aucune synchronisation. Il actualise le panneau des capacités toutes les 30 secondes quand la page est visible, sans prolonger la session. Les filtres, le graphique, la page et le défilement horizontal du tableau sont conservés. Voir les [commandes](capacities.md).


## Échéances indépendantes

Chaque valeur en secondes a priorité. Si elle est vide, une ancienne valeur explicite SYNC_INTERVAL_MINUTES continue de s’appliquer à cette source. En l’absence des deux, le défaut de la source s’applique. Un ancien fichier contenant uniquement SYNC_INTERVAL_MINUTES=10 conserve donc ses trois cycles de dix minutes. Les exemples fournissent les trois réglages recommandés.

Le premier cycle traite les trois sources. Ensuite l’horloge monotone détermine les sources échues. Une seule exécution séquentielle les groupe puis effectue le rapprochement. Un traitement lent peut retarder une échéance. Aucune exécution parallèle et aucune file de rattrapage par intervalle manqué. Le verrou PostgreSQL sync_network est partagé avec la commande manuelle. Une contention ou exception de boucle entraîne une nouvelle tentative après au plus dix secondes. L’échec isolé d’une source conserve ses données valides et la source est retentée à sa prochaine échéance. Après arrêt brutal, le prochain détenteur du verrou identifie les exécutions interrompues.

NetBox contrôle la pagination, les doublons, les compteurs et les identifiants. Les réponses Oxidized mal formées, vides ou avec des noms absents ou répétés ne permettent pas de marquer un nœud absent. Une liste valide mais tronquée sans métadonnée de comptage ne peut pas toujours être distinguée d’un retrait légitime. Le seuil de protection reste actif. Les fichiers Git restent en lecture seule. Le worker lit les versions depuis son propre montage via LocalReader et read_masked, sans imposer le démarrage du service de lecture web.

Le tableau de bord signale une source obsolète au-delà de deux intervalles sans réussite. Les trois heures sont celles des derniers succès connus. Une absence de succès ou un échec indique des données partielles. La mention désactivée dépend de la configuration du web. Elle suppose que les paramètres web et sync ont été appliqués ensemble. La connexion interrompue indique un échec de communication entre navigateur et portail.
