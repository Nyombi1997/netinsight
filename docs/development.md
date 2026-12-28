# Développement local

Ce guide décrit l'environnement de développement local de Config Portal.
Il est totalement indépendant de la production (VM 10.169.153.250).

## Prérequis

- Ubuntu avec Docker Engine et le plugin Docker Compose v2.
- Utilisateur membre du groupe `docker`.
- `git`, `curl`, `python3` (ou `openssl`) sur le poste.
- Port local 8095 libre (modifiable via `DEV_APP_PORT`).

## Principe

`docker-compose.dev.yml` définit un projet Compose distinct,
`config-portal-dev` :

- `config-portal-dev-db` : PostgreSQL 17 local, volume
  `config_portal_dev_postgres_data`, aucun port publié sur l'hôte.
- `config-portal-dev-web` : même image que la production
  (`docker/Dockerfile`), mais :
  - le dossier `backend/` est monté dans `/app` : les modifications
    Python et HTML sont prises en compte sans reconstruire l'image ;
  - le serveur est `manage.py runserver` avec rechargement automatique ;
  - le conteneur tourne avec l'UID/GID de l'utilisateur local
    (`LOCAL_UID`/`LOCAL_GID`), les fichiers créés (migrations, etc.)
    vous appartiennent ;
  - publié uniquement sur `127.0.0.1:8095`.
- Réseau dédié `config_portal_dev_network`.

- `config-portal-dev-sync` (profil Compose `sync`, jamais démarré par
  défaut) : boucle de synchronisation `sync_scheduler`. Seul ce service
  reçoit les variables d'intégration et le jeton NetBox ; le service web
  n'en reçoit aucune.

Les intégrations (NetBox, Oxidized, dépôt Git) sont désactivées par
défaut : `NETBOX_URL`, `OXIDIZED_URL` et `OXIDIZED_GIT_PATH` sont vides
dans `.env.local`. Ne jamais y placer les valeurs de production sans
autorisation.

L'environnement local fonctionne en **mode démonstration**
(`APP_ENV=development`, `DEMO_MODE=true`, valeurs par défaut de
`docker-compose.dev.yml`) : données fictives, sans réseau d'entreprise.
Voir [demo.md](demo.md).

## Fichier .env.local

Créé automatiquement par `./scripts/dev.sh` (ou `./scripts/test.sh`)
à partir de `.env.local.example`, avec les droits `600` :

- `DJANGO_SECRET_KEY` et `POSTGRES_PASSWORD` sont générés aléatoirement
  (jamais affichés) ;
- `LOCAL_UID` et `LOCAL_GID` sont remplis avec `id -u` / `id -g`.

Les valeurs déjà présentes ne sont jamais écrasées. Le fichier est
exclu de Git ; les scripts refusent de continuer s'il est versionné.

Le mot de passe PostgreSQL est fixé à la création du volume :
le modifier ensuite dans `.env.local` empêcherait la connexion
(voir « Réinitialiser la base locale »).

## Commandes

| Action | Commande |
|---|---|
| Démarrer (construction, migrations, contrôle HTTP) | `./scripts/dev.sh` |
| Démarrer sans reconstruire l'image | `./scripts/dev.sh --no-build` |
| Démarrer sans appliquer les migrations | `./scripts/dev.sh --no-migrate` |
| Démarrer puis suivre les journaux | `./scripts/dev.sh --logs` |
| Journaux (tous / web / db) | `./scripts/logs-dev.sh [web\|db]` |
| Journaux sans suivi | `./scripts/logs-dev.sh --no-follow --tail 100` |
| Arrêter (conteneurs conservés) | `./scripts/stop-dev.sh` |
| Arrêter et supprimer conteneurs + réseau | `./scripts/stop-dev.sh --remove` |
| Tous les contrôles et tests | `./scripts/test.sh` |
| Tests d'une application | `./scripts/test.sh accounts` |
| Données de démonstration (seed_demo) | `./scripts/demo.sh` |
| Seconde synchronisation / simulation | `./scripts/demo.sh --sync` / `--dry-run` |
| Boucle de synchronisation locale | `SYNC_ENABLED=true dcdev --profile sync up -d sync` |
| Journaux de la synchronisation | `./scripts/logs-dev.sh sync` |
| Aide d'un script | `./scripts/<script>.sh --help` |

Aucun script ne supprime le volume de données.

Raccourci utile pour les commandes Django :

```bash
alias dcdev='docker compose -f docker-compose.dev.yml --env-file .env.local'
dcdev exec web python manage.py shell
dcdev exec web python manage.py showmigrations
dcdev exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
dcdev exec web python manage.py sync_network --dry-run
```

## Administrateur local

Aucun compte n'est créé automatiquement. Créez le vôtre (mot de passe
saisi de façon interactive, 12 caractères minimum) :

```bash
docker compose -f docker-compose.dev.yml --env-file .env.local \
    exec web python manage.py createsuperuser
```

Puis connectez-vous sur http://127.0.0.1:8095/.

Déverrouiller un compte bloqué après 5 échecs :

```bash
docker compose -f docker-compose.dev.yml --env-file .env.local \
    exec web python manage.py shell -c \
    "from axes.utils import reset; print(reset(username='<identifiant>'))"
```

(`python manage.py axes_reset` déverrouille tous les comptes.)

## Migrations

1. Modifier les modèles.
2. Générer : `dcdev exec web python manage.py makemigrations <app>`
3. Inspecter le fichier généré et le plan :
   `dcdev exec web python manage.py migrate --plan`
4. Appliquer localement : `dcdev exec web python manage.py migrate`
5. Vérifier : `./scripts/test.sh` (échoue si une migration manque).

Les fichiers de migration sont versionnés et déployés avec le code.

## Tests

`./scripts/test.sh` exécute, dans l'ordre :

1. la validation de `docker-compose.dev.yml` et `docker-compose.yml` ;
2. la vérification que `.env` et `.env.local` sont exclus de Git ;
3. `manage.py check` ;
4. `manage.py makemigrations --check --dry-run` ;
5. les tests Django sur une base PostgreSQL de test temporaire.

Répartition des tests :

| Fichier | Couverture |
|---|---|
| `backend/accounts/tests.py` | Authentification : accès anonymes, connexion, déconnexion, CSRF, sessions, verrouillage |
| `backend/core/tests.py` | Dates UTC, masquage des secrets, verrou PostgreSQL, garde-fous d'environnement |
| `backend/integrations/tests/test_netbox.py` | Pagination, champs absents, jeton (redirections, liens externes), erreurs HTTP, archivage, retrait massif, doublons |
| `backend/integrations/tests/test_oxidized.py` | Import, `vars` jamais stocké, dates, succès puis échec, doublons, statuts inconnus |
| `backend/integrations/tests/test_git.py` | Import initial / incrémental, multi-fichiers, renommages, suppressions, historique réécrit, chemins invalides, dépôt source non modifié |
| `backend/integrations/tests/test_matching.py` | Règles de rapprochement, conflits, unicité, renommages, statuts |
| `backend/integrations/tests/test_sync.py` | Moteur : idempotence, dry-run, défaillance partielle, concurrence, nettoyage des erreurs, commandes |
| `backend/integrations/tests/test_demo.py` | Jeu de démonstration, protections de `seed_demo`, volumes importés, idempotence |
| `backend/integrations/tests/test_admin.py` | Permissions et lecture seule de l'administration |
| `backend/accounts/test_roles.py` | Profils et matrice de permissions, `init_roles` idempotent, superutilisateur préservé, administration des comptes, journal des connexions (succès, échec, déconnexion, verrouillage, IP, aucun mot de passe) |
| `backend/configurations/tests.py` | Masquage Cisco / Juniper / Huawei / MikroTik / PEM et blocages, comparateur (compteurs, numéros de lignes, surlignage, échappement, repli, mode unifié), validation des références Git, service config-reader et lecteur distant, accès interdits, comparateur et recherche sur la démonstration, filtres du journal |
| `backend/dashboard/tests.py` | Indicateurs (37 succès Oxidized / 34 succès consolidés, taux, non supervisés), filtres, liens, API JSON, compte sans profil |
| `backend/devices/tests.py` | Inventaire (filtres, tri, pagination), export CSV (permission, audit, injection de formules), onglets selon le profil, périmètre, zones |
| `backend/audit/tests.py` | Journal immuable (Django et PostgreSQL), nettoyage des détails, workflow de justification et séparation des rôles, fenêtres de maintenance, attribution (confirmée, corrélée, à vérifier, hors fenêtre, manuelle), absence de source, activité de démonstration |

Les classes de `core/testing.py` (`DemoPortalTestCase`) synchronisent le
jeu de démonstration dans un dépôt temporaire avant leurs tests (environ
5 à 10 secondes par classe).

Après compilation locale, `./scripts/test.sh --no-build` réutilise
l’image de développement existante. Les tests de non-régression couvrent
aussi la session pendant le rafraîchissement automatique, les filtres
géographiques, les heures ouvrées, les consultations sans journal disponible
et le refus des données non masquées par le contrat de conformité.

Les tests n'utilisent aucun service réel : réponses HTTP simulées
(toute autre URL est refusée) et dépôts Git temporaires.

## Ressources graphiques (Tailwind, police, Chart.js, icônes)

Les ressources sont compilées localement dans `frontend/` puis copiées
dans `backend/static/` (fichiers versionnés ; la production n'a pas
besoin de Node.js) :

```bash
./scripts/build-assets.sh      # npm ci au premier lancement, puis compilation
```

- Classes Tailwind : détectées dans les gabarits, les vues et les
  scripts (`frontend/tailwind.config.js`). Recompiler après l'ajout d'une
  classe.
- Icônes Lucide : utiliser `{% icon "nom" %}` ; seul le sous-ensemble
  utilisé est inclus dans `static/img/icons.svg`. Une icône dynamique
  (nom dans une variable) doit être mentionnée dans un commentaire
  `icon="nom"` pour être incluse. La compilation échoue si un nom
  n'existe pas.
- Suivre la [palette claire permanente](design-system.md#couleurs).
- Pas de script en ligne (Content-Security-Policy) : passer les données
  aux scripts par `json_script` ou des attributs `data-*`.

## Dépendances

Les dépendances Python sont dans `backend/requirements.txt`. Après
modification, reconstruire : `./scripts/dev.sh` (la reconstruction
est faite par défaut).

## Réinitialiser la base locale

Opération destructive, uniquement sur la base LOCALE et volontairement
manuelle :

```bash
./scripts/stop-dev.sh --remove
docker volume rm config_portal_dev_postgres_data
rm -rf backend/var/demo        # dépôt Git de démonstration (facultatif)
./scripts/dev.sh
```

## Dépannage

- **Port déjà utilisé** : changer `DEV_APP_PORT` dans `.env.local`.
- **Échec d'authentification PostgreSQL** : le mot de passe de
  `.env.local` ne correspond plus au volume (voir ci-dessus).
- **Fichiers appartenant à root dans backend/** : vérifier
  `LOCAL_UID`/`LOCAL_GID` dans `.env.local`.
- **Avertissement `axes.W006`** : le verrouillage se fait par
  identifiant seul (choix actuel, voir les points ouverts du README).

## Interface v0.4.0

Lire le [système graphique](design-system.md). Modifier les sources de
`frontend/src/app.css`, la configuration Tailwind et les gabarits ou
scripts concernés. Lancer `./scripts/build-assets.sh` puis vérifier les
fichiers générés de `backend/static/`. Avec `./scripts/dev.sh`, ouvrir
[le portail local](http://127.0.0.1:8095/). Utiliser la démonstration déjà
présente. Conserver les noms des ressources dans les appels au tag
`asset`. Après compilation, recharger normalement et vérifier la nouvelle
valeur de `?v=` pour la ressource modifiée.

Configurer le navigateur en mode sombre et enregistrer `ni-theme=dark`
et `theme=dark` dans localStorage. Recharger et vérifier le rendu clair,
le retrait des deux clés et la conservation de `ni-compact`.
Tester les trois profils, la touche Échap, Ctrl + K,
le focus après fermeture, le filtre de période et le retour sur une URL
filtrée. Contrôler la largeur du document à 360, 390, 768, 1024, 1366,
1440, 1600 et 1920 px. Pour le comparateur, vérifier les signes + et −,
la recherche et la navigation dans les deux modes. Les captures partagées
doivent exclure toute identité personnelle et toute donnée réelle.

Terminer avec `./scripts/test.sh`, `python3 scripts/tests/deploy.py`
et `git diff --check`. Les simulations utilisent des doubles locaux.
