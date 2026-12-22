# Déploiement en production

Destination : `oxidized@10.169.153.250:/home/oxidized/config-portal`

Le déploiement est effectué **uniquement sur demande explicite**, avec
`scripts/deploy.sh`, après des tests locaux réussis.

## Préparation 0.3.2

Aucun déploiement effectué pour cette version. Suivre la
[liste de contrôle](production-checklist.md) avant toute opération.
La simulation isolée a utilisé `scripts/lib/release.sh` dans des projets
Docker temporaires. Ne jamais lancer `deploy.sh` pour une répétition
hors ligne, son mode `--dry-run` interroge la VM.

Le script exige les ressources compilées et le verrou Python dans
la révision cible. Si sync ou config-reader tourne, la mise à jour
est bloquée avant la sauvegarde. Prévoir une fenêtre approuvée pour
coordonner ces services, éviter des écritures concurrentes et relancer
uniquement les profils précédemment autorisés avec la même image.
Conserver le fichier distant, compléter manuellement les paramètres
manquants sans exporter sa valeur. Le nouveau réseau reader est interne.
La création ou modification de réseaux exige une validation préalable.

## Prérequis

- Accès SSH à `oxidized@10.169.153.250` depuis le poste local
  (clé SSH recommandée).
- Sur la VM : `git`, `curl`, Docker Compose avec prise en charge de `up --wait`, utilisable par `oxidized`,
  fichier `.env` présent dans `/home/oxidized/config-portal`.
- Le dépôt local contient l'historique de la production
  (`git fetch origin` si besoin).

## Procédure recommandée

```bash
# 1. Tests locaux
./scripts/test.sh

# 2. Commit puis tag de la version validée
git commit ...
git tag -a v0.3.2 -m "Config Portal v0.3.2"

# 3. Simulation : inspection de la VM et plan, sans modification
./scripts/deploy.sh --dry-run --ref v0.3.2

# 4. Déploiement (demande la saisie de DEPLOYER)
git switch --detach v0.3.2   # ou rester sur main si HEAD = v0.3.2
./scripts/deploy.sh --ref v0.3.2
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
4. Validation silencieuse de Compose avec les profils sync et reader.
5. Reconstruction en cas de modification du backend, de Docker, du
   frontend, de Compose ou de `.dockerignore`.
6. `check --deploy`, recherche des migrations manquantes, collecte des
   fichiers statiques, `migrate --plan` enregistré, `migrate --noinput`,
   `migrate --check` puis refus des données marquées comme fictives.
   Examiner les migrations sur une répétition avant l’autorisation.
7. Démarrage du seul web avec `--no-deps --wait` et délai de 120 s.
8. Vérification des deux sondes, de la connexion et de la redirection
   anonyme, puis vérification HTTP par le port local.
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
   dépôt (droit de lecture minimal préalablement validé).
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

## Version 0.3.0 : points spécifiques

- Migrations : `accounts.0001`, `audit.0001`, `audit.0002` (déclencheur),
  `core.0001`, `configurations.0002` (colonne nullable + index),
  `devices.0002`. Sauvegarde de la base avant application (assurée par
  le script) ; vérifier `migrate --plan` dans le plan affiché.
- Les groupes Lecteur / Ingénieur / Administrateur sont créés
  automatiquement après `migrate` ; `python manage.py init_roles` peut
  être relancé sans risque. Les superutilisateurs existants ne sont pas
  modifiés. Attribuer ensuite un profil à chaque compte
  (Administration > Utilisateurs).
- Ressources graphiques : compilées localement
  (`./scripts/build-assets.sh`) et versionnées ; aucun Node.js n'est
  nécessaire sur la VM.
- `ConfigVersion.device` n'est renseigné qu'à la prochaine
  synchronisation : tant que le service `sync` n'est pas activé, le
  journal des changements reste vide en production.
- Nouvelles variables (`.env.example`) : `CONFIG_READER_*`,
  `CONFIG_SEARCH_*`, `AUDIT_TRUSTED_PROXY_COUNT`. Toutes ont une valeur
  par défaut sûre (lecture des configurations désactivée).
- `docker-compose.yml` change (variables du service web, service
  `config-reader`) : `--allow-compose-change` requis après examen du
  différentiel.

## Service de lecture des configurations (préparé, non activé)

`docker-compose.yml` déclare un service `config-reader`
(`config-portal-reader`) :

- profil Compose `reader` : jamais démarré par défaut ni par le script ;
- même image, `gunicorn configurations.reader_service:application`
  (WSGI sans Django ni base de données) ;
- seul service à monter le dépôt Git Oxidized pour la consultation, en
  **lecture seule** ; aucun port publié (réseau interne uniquement) ;
- ne renvoie que du contenu masqué ; exige un jeton hors sondes ;
- système de fichiers en lecture seule, `no-new-privileges`.

### Activation (sur demande explicite uniquement)

1. Générer un jeton et l'ajouter à `.env` sur la VM :
   `CONFIG_READER_TOKEN=…` (ne jamais l'afficher ni le journaliser).
2. Vérifier que l'UID du conteneur peut lire le dépôt.
3. `docker compose --profile reader up -d config-reader`
4. Dans `.env` : `CONFIG_READER_MODE=remote`, puis recréer le service
   web (`docker compose up -d web`).
5. Contrôle avec un compte Ingénieur : onglet « Configuration actuelle »
   d'un équipement ; vérifier que les secrets apparaissent `[masqué]`.

Avant l'ouverture aux ingénieurs, valider le masquage sur un échantillon
représentatif des configurations réelles (sur la VM, sans les copier en
local).

Désactivation : `CONFIG_READER_MODE=disabled`, recréer `web`, puis
`docker compose --profile reader stop config-reader`.

## Retour arrière

Déclencher la procédure en cas d’échec de migration, d’indisponibilité
persistante, de refus des sondes ou de régression des accès. Geler les
écritures avec accord de l’exploitation. Conserver la base courante
et un second dump avant toute bascule. Ne jamais restaurer sur NetBox.

1. Identifier le répertoire horodaté, contrôler les deux révisions, le
   tag de sauvegarde, l’image précédente et le plan des migrations.
   Comparer au schéma effectif. Ne pas redémarrer l’ancienne application
   tant que la compatibilité n’est pas établie.
2. Si le schéma est incompatible, restaurer dans une base **neuve et
   exclusive**. Exemple réservé à une intervention approuvée, avec
   `TS` validé et le nom de destination libre.

   ```bash
   docker compose exec -T db sh -ec 'createdb -U "$POSTGRES_USER" portal_restore'
   docker compose exec -T db sh -ec 'pg_restore --exit-on-error --single-transaction --no-owner -U "$POSTGRES_USER" -d portal_restore' < "/home/oxidized/config-portal-backups/$TS/config_portal.dump"
   ```

3. Vérifier migrations, nombres d’objets, comptes, déclencheurs et audit.
   Réconcilier les écritures intervenues après le dump. Une restauration
   seule ne les reporte pas. Après accord, orienter le web vers la base
   restaurée en conservant les autres paramètres et la base originale.
4. Après vérification d’un arbre propre, revenir au tag `predeploy-$TS`
   du **portail** et réaffecter l’image sauvegardée
   `config-portal-web:predeploy-$TS` à `config-portal-web:local`.
   Examiner les variables exigées par cette révision sans écraser
   les secrets. Si un élément manque, suspendre la bascule.
5. Recréer uniquement le web avec `docker compose up -d --no-deps web`.
   Vérifier la connexion, le refus anonyme, les sondes si présentes,
   les droits, la cohérence des données et l’audit. Ne réactiver les
   services optionnels qu’après validation de leur compatibilité.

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

## Validation historique du script avant la 0.3.2

La version initiale du script a été testée sans connexion à la VM, dans une simulation
locale (dépôt cloné à v0.1.0, `ssh`, `docker` et `curl` simulés) :
plan `--dry-run`, refus sur modification distante, `.env` absent ou
absence de confirmation, déploiement complet, relance sans changement,
échec HTTP puis retour arrière. Le premier déploiement réel doit être
précédé d'un `--dry-run` sur la VM.
