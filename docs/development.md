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

Les intégrations (NetBox, Oxidized, dépôt Git) sont désactivées par
défaut : `NETBOX_URL`, `OXIDIZED_URL` et `OXIDIZED_GIT_PATH` sont vides
dans `.env.local`. Ne jamais y placer les valeurs de production sans
autorisation.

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
| Aide d'un script | `./scripts/<script>.sh --help` |

Aucun script ne supprime le volume de données.

Raccourci utile pour les commandes Django :

```bash
alias dcdev='docker compose -f docker-compose.dev.yml --env-file .env.local'
dcdev exec web python manage.py shell
dcdev exec web python manage.py showmigrations
dcdev exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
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

Les tests d'authentification sont dans `backend/accounts/tests.py`
(accès anonymes, connexion, déconnexion, CSRF, sessions, verrouillage).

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
