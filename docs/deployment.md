# Déploiement en production

Destination : `oxidized@10.169.153.250:/home/oxidized/config-portal`

Le déploiement est effectué **uniquement sur demande explicite**, avec
`scripts/deploy.sh`, après des tests locaux réussis.

## Prérequis

- Accès SSH à `oxidized@10.169.153.250` depuis le poste local
  (clé SSH recommandée).
- Sur la VM : `git`, `curl`, Docker Compose utilisable par `oxidized`,
  fichier `.env` présent dans `/home/oxidized/config-portal`.
- Le dépôt local contient l'historique de la production
  (`git fetch origin` si besoin).

## Procédure recommandée

```bash
# 1. Tests locaux
./scripts/test.sh

# 2. Commit puis tag de la version validée
git commit ...
git tag -a v0.2.0 -m "Config Portal v0.2.0"

# 3. Simulation : inspection de la VM et plan, sans modification
./scripts/deploy.sh --dry-run --ref v0.2.0

# 4. Déploiement (demande la saisie de DEPLOYER)
git switch --detach v0.2.0   # ou rester sur main si HEAD = v0.2.0
./scripts/deploy.sh --ref v0.2.0
```

Options : `--dry-run`, `--ref REF`, `--skip-tests`,
`--allow-compose-change`, `--yes`, `--help`.

## Ce que fait le script

### 1. Contrôles locaux
- Révision à déployer résolue (tag, commit ou branche ; défaut `HEAD`).
- Modifications locales non commitées signalées ; déploiement refusé
  tant qu'elles existent (simple avertissement en `--dry-run`).
  Seuls les commits sont déployés.
- Refus si la révision contient un fichier `.env` versionné.
- Exécution de `./scripts/test.sh` (sauf `--skip-tests` ou
  `--dry-run`) ; la révision doit alors être `HEAD`.

### 2. Inspection de la destination (lecture seule)
Une connexion SSH vérifie : utilisateur, répertoire, racine du dépôt
Git, branche active (`main`), absence de modification non enregistrée
(fichiers modifiés ou non suivis), présence de `.env` et absence de
versionnement de `.env`, projet Compose `config-portal`, Docker
disponible, `config-portal-db` sain, `curl` présent, 1 Go libre,
absence de verrou de déploiement.

Le déploiement est refusé si la révision distante n'est pas un ancêtre
de la révision à déployer (mise à jour non linéaire ou commits faits
directement sur la VM).

### 3. Plan
Commits, fichiers modifiés, nécessité de reconstruire l'image,
fichiers de migration modifiés. Une modification de
`docker-compose.yml` est affichée et exige `--allow-compose-change`.
En `--dry-run`, le script s'arrête ici.

### 4. Confirmation
Saisie de `DEPLOYER` (ou `--yes` en non interactif).

### 5. Transfert
`git push` vers la référence technique `refs/deploy/incoming` de la VM :
**la branche active distante n'est jamais poussée**, le répertoire de
travail n'est pas modifié à ce stade.

### 6. Exécution sur la VM (script unique, sous verrou)
1. Revérification de l'état (aucun changement depuis l'inspection).
2. **Point de restauration** dans
   `/home/oxidized/config-portal-backups/<horodatage UTC>/` (droits 700) :
   - `previous_commit`, `target_commit` ;
   - tag Git `predeploy-<horodatage>` sur l'ancienne révision ;
   - copie `env.backup` du `.env` (600, reste sur la VM) ;
   - image `config-portal-web:predeploy-<horodatage>` ;
   - **sauvegarde de la base du portail** `config_portal.dump`
     (`pg_dump -Fc`, validée par `pg_restore --list`).
3. `git merge --ff-only` : seuls les fichiers versionnés changent.
   `.env`, volumes PostgreSQL, fichiers ignorés et `.git` sont préservés.
   Aucun `rsync`, aucun `--delete` : un fichier n'est supprimé que si
   sa suppression a été commitée.
4. `docker compose config --quiet` (sans affichage des secrets).
5. `docker compose build web` si `backend/`, `docker/` ou
   `.dockerignore` ont changé.
6. `migrate --plan` (enregistré dans `migrate_plan.txt`), puis
   `migrate --noinput` uniquement s'il reste des migrations.
7. `docker compose up -d --no-deps web` : seul le service web est
   recréé ; `db`, NetBox et Oxidized ne sont pas touchés.
8. Vérification HTTP : `/connexion/` → 200 et `/` anonyme → 302.
9. Suppression de `refs/deploy/incoming` et du verrou.

Le script n'exécute jamais `docker system prune`, `docker compose down`,
`rsync --delete`, ni aucune commande sur NetBox ou Oxidized.

## Service de synchronisation (préparé, non activé)

`docker-compose.yml` déclare un service `sync` (`config-portal-sync`) :

- profil Compose `sync` : il n'est démarré ni par `docker compose up -d`
  ni par `scripts/deploy.sh` (qui ne recrée que `web`) ;
- `SYNC_ENABLED=false` par défaut : même démarré, il ne contacte aucune
  source ;
- même image que `web`, commande `python manage.py sync_scheduler`
  (toutes les `SYNC_INTERVAL_MINUTES`, verrou PostgreSQL contre les
  chevauchements) ; le service web ne dépend pas de lui ;
- seul service à recevoir `NETBOX_TOKEN` et les URL d'intégration ;
- dépôt Git Oxidized monté **en lecture seule** :
  `${OXIDIZED_GIT_HOST_PATH}:/data/oxidized/configs.git:ro` ;
- système de fichiers en lecture seule (`read_only`, `/tmp` en tmpfs),
  `no-new-privileges`, `APP_ENV=production` et `DEMO_MODE=false` imposés ;
- `host.docker.internal` résolu vers l'hôte (NetBox port 8000,
  Oxidized port 8888).

Ce déploiement modifie `docker-compose.yml` : `--allow-compose-change`
est requis, après examen du différentiel affiché par le script.

### Activation (sur demande explicite uniquement)

1. Compléter `.env` sur la VM (variables de `.env.example`) :
   `NETBOX_URL`, `NETBOX_TOKEN` (jeton en lecture seule), `OXIDIZED_URL`,
   `OXIDIZED_GIT_HOST_PATH`. Ne jamais afficher `.env` ni exécuter
   `docker compose config` sans `--quiet`.
2. Vérifier que l'utilisateur du conteneur (UID 10001) peut **lire** le
   dépôt (`configs.git` lisible par tous, ou adaptation documentée).
3. Simulation, sans écriture :
   ```bash
   docker compose --profile sync run --rm sync python manage.py sync_network --dry-run
   ```
4. Si le rapport est cohérent, première synchronisation réelle manuelle :
   ```bash
   docker compose --profile sync run --rm sync python manage.py sync_network
   ```
5. Puis activation de la boucle : `SYNC_ENABLED=true` dans `.env` et
   `docker compose --profile sync up -d sync`.

Désactivation : `docker compose --profile sync stop sync` (les données
importées sont conservées). `seed_demo` est refusé en production.

## Retour arrière

Le script affiche l'horodatage `TS` du point de restauration. Sur la VM :

```bash
ssh oxidized@10.169.153.250
cd /home/oxidized/config-portal
TS=<horodatage affiché>

# 1. Code : retour à la révision précédente
#    (--keep refuse d'écraser des modifications locales)
git reset --keep "predeploy-$TS"

# 2. Image : réutiliser l'image précédente, sans reconstruction
docker image tag "config-portal-web:predeploy-$TS" config-portal-web:local
docker compose up -d --no-deps web

# 3. Contrôle
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8090/connexion/
```

### Restauration de la base (uniquement si des migrations ont été appliquées)

Consulter `/home/oxidized/config-portal-backups/$TS/migrate_plan.txt`.
Si des migrations ont modifié le schéma et que l'ancienne version
n'est pas compatible, restaurer la sauvegarde. **Les données écrites
depuis la sauvegarde seront perdues.**

```bash
cd /home/oxidized/config-portal
docker compose stop web
docker compose exec -T db sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' \
  < "/home/oxidized/config-portal-backups/$TS/config_portal.dump"
docker compose up -d --no-deps web
```

Seule la base du portail (`config-portal-db`) est concernée ; la base
NetBox n'est jamais touchée.

### Après un retour arrière

La VM est revenue à une révision antérieure : le déploiement suivant
d'une révision plus récente reste une avance rapide et fonctionne
normalement. Corriger le problème localement, tester, créer un
nouveau tag, puis redéployer.

## Entretien des points de restauration

Chaque déploiement conserve un dossier de sauvegarde, un tag Git et
une image Docker. Ils ne sont jamais supprimés automatiquement.
Nettoyage manuel et ciblé, après vérification :

```bash
docker image rm config-portal-web:predeploy-<TS>
git tag -d predeploy-<TS>
rm -r /home/oxidized/config-portal-backups/<TS>
```

Ne jamais utiliser `docker system prune` ou `docker image prune -a`.

## Validation du script

Le script a été validé sans connexion à la VM, dans une simulation
locale (dépôt cloné à v0.1.0, `ssh`, `docker` et `curl` simulés) :
plan `--dry-run`, refus sur modification distante, `.env` absent ou
absence de confirmation, déploiement complet, relance sans changement,
échec HTTP puis retour arrière. Le premier déploiement réel doit être
précédé d'un `--dry-run` sur la VM.
