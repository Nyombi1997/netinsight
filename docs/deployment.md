# Déploiement en production

Destination : `oxidized@10.169.153.250:/home/oxidized/config-portal`

Le déploiement est effectué **uniquement sur demande explicite**, avec
`scripts/deploy.sh`, après des tests locaux réussis.

## Incident v0.3.2 et reprise avec le correctif 0.3.2.1

Le premier essai a transféré les objets Git et créé une sauvegarde.
D’après les constats sur la VM, HEAD est resté à `aee6204` (v0.1.0),
sans fusion ni marqueur. Les anciennes sondes répondent 404.
La lecture de stdin par une commande enfant de `bash -s` reproduit
localement cet arrêt avec code zéro. L’identité du lecteur sur la VM
reste à confirmer. Chaque exécution SSH reçoit désormais un groupe Bash
entièrement lu avant exécution, avec entrée standard sur `/dev/null`.
Seuls `pg_restore` et le contrôle Python reçoivent explicitement leur
archive ou leur heredoc. La bibliothèque de déploiement est celle du
poste local validé, y compris lors du passage depuis une ancienne version.

Pour une répétition hors ligne, lancer `python3 scripts/tests/deploy.py`.
Cette suite remplace SSH, Git, Docker et curl dans un répertoire temporaire.
Elle simule le retour au code et à l’image antérieurs sur schéma compatible.
Une restauration PostgreSQL réelle sur base fictive reste à répéter.
Le mode `--dry-run` du script de production contacte la VM.

Avant toute intervention, suivre la [liste de contrôle](production-checklist.md).
Conserver l’ancien point et les tags. Ne jamais créer le marqueur à la main.
Si l’inspection confirme encore `aee6204`, suivre la procédure **normale**
ci-dessous, sans `--resume`. Le script créera un autre point avant la fusion.
Aucune restauration de base n’est indiquée par les seuls constats rapportés.

Le script exige les ressources compilées et le verrou Python dans
la révision cible. La simulation recense les services actifs du projet Compose, sans les conteneurs ponctuels. Le script met à jour seulement le web et les services optionnels déjà actifs. Un changement de la liste après inspection interrompt l’opération. L’image active de chacun est conservée par tag dans le point de restauration. Le service sync garde son état réel SYNC_ENABLED, y compris si le conteneur tournait avec la boucle désactivée.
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

Après autorisation séparée du commit et du tag, utiliser la révision
corrigée, propre, avec HEAD local égal au tag validé. Les commandes
suivantes supposent que le tag proposé `v0.3.2.1` existe. Rester sur
le script corrigé pendant toute la procédure.

```bash
python3 scripts/tests/deploy.py
./scripts/test.sh
# Après autorisation de consulter la VM
./scripts/deploy.sh --dry-run --ref v0.3.2.1
git diff aee6204 v0.3.2.1 -- docker-compose.yml
# Seulement après accord de déploiement et validation des réseaux et de Compose
./scripts/deploy.sh --ref v0.3.2.1 --allow-compose-change
```

Remplacer `aee6204` par le SHA observé si la situation a changé.
Le script signale le changement Compose sans en journaliser le contenu.
Saisir `DEPLOYER` après examen du plan. Réserver `--yes` aux interventions
déjà approuvées et `--skip-tests` à une révision déjà validée localement.

## Déploiement partiel avec HEAD déjà à la cible

Le lancement ordinaire vérifie le dernier point horodaté et l’état réel.
Un point incomplet, une ancienne version sans preuve d’image ou un
contrôle en échec entraîne une sortie non nulle. Un simple transfert
dans `refs/deploy/incoming` ne déplace pas HEAD.

Examiner le dernier journal, `previous_commit`, `target_commit`, le tag
image dans `previous_image`, l’ID construit dans `built_image` et
`migrate_plan.txt`. Un plan ne prouve pas l’application des migrations.
Vérifier le schéma effectif, les migrations partiellement exécutées,
la compatibilité de l’image active et les changements Compose depuis
le dernier état stable. Si le web est arrêté ou son image absente,
suspendre la reprise et suivre la procédure de récupération approuvée.

Après correction de la cause et validation explicite, uniquement si
HEAD correspond à la cible, utiliser les deux commandes suivantes
avec les mêmes autorisations que pour un déploiement normal.

```bash
./scripts/deploy.sh --dry-run --resume --ref v0.3.2.1
./scripts/deploy.sh --resume --ref v0.3.2.1
```

La reprise crée un nouveau point et rejoue construction, contrôles,
migrations, démarrage et validation. Son tag Git peut déjà désigner le
nouveau code alors que l’image active est ancienne. Conserver le point
antérieur à la première fusion pour retrouver un ensemble cohérent.

## Les dix étapes

1. Contrôler le dépôt local, les ressources, les tests et l’absence de
   secrets versionnés. Inspecter utilisateur, branche, propreté, espace,
   verrou, Compose, PostgreSQL et `.env` distant ignoré. Vérifier l’avance
   rapide. La simulation s’arrête avant confirmation et transfert.
   Après accord, transférer uniquement vers `refs/deploy/incoming`.
2. Sous verrou, revérifier la destination et les services optionnels.
   Créer `/home/oxidized/config-portal-backups/<TS>` en UTC (700).
   Vérifier le tag Git `predeploy-<TS>`, la copie conforme `env.backup`,
   les fichiers de suivi et l’archive (600). Taguer par ID l’image du
   conteneur actif et vérifier ce tag Docker. Le tag conserve l’image
   sur le même hôte. Contrôler le dump non vide avec `pg_restore --list`
   puis lire toute l’archive avec `pg_restore --file=/dev/null`.
3. Fusionner avec `git merge --ff-only`, vérifier HEAD et valider Compose
   avec `--quiet`, profils sync et reader inclus.
4. Reconstruire web même en reprise et enregistrer son ID.
5. Exécuter les contrôles Django et collecter les fichiers statiques.
6. Enregistrer le plan, appliquer les migrations, vérifier leur état
   et refuser les données fictives.
7. Démarrer web avec `--no-deps --wait` (120 secondes). Mettre à jour config-reader puis sync uniquement s’ils figuraient dans le relevé initial et tournent toujours. Si sync est actif, une connexion indépendante garde les verrous PostgreSQL sync_network et capacities depuis la sauvegarde de base jusqu’à la fin des recréations. Un verrou déjà occupé empêche la migration. Attendre la fin du travail avant une autre simulation.
8. Contrôler les images et les états des services optionnels, la sonde du lecteur et les migrations dans sync. Répéter ces contrôles à l’étape 9. Tester les routes depuis web, les deux conteneurs et leurs sondes,
   l’image active, PostgreSQL, les migrations et les réponses HTTP
   publiées. Écrire `deployed_ok` avec le SHA complet et un saut de ligne.
9. Dans un nouveau processus SSH, contrôler le marqueur exact du point
   courant, HEAD, les états `running healthy` de web et db, l’image,
   `pg_isready`, `migrate --check`, puis `/connexion/` (200), `/` (302),
   `/health/live/` (200) et `/health/ready/` (200) sans suivre les redirections.
10. Confirmer uniquement après réception de la réponse finale attendue
    contenant le chemin et le SHA. En cas d’erreur, relever étape, code et
    chemin prévu. Un point peut être incomplet ou absent. Une interruption
    après écriture du marqueur impose une nouvelle vérification complète.

Aucun retour arrière automatique. Le script ne lance ni `docker compose down`,
ni nettoyage de volumes ou d’images, ni commande sur NetBox ou Oxidized.

## Service de synchronisation (préparé, non activé)

`docker-compose.yml` déclare un service `sync` (`config-portal-sync`) :

- profil Compose `sync` : il n'est démarré ni par `docker compose up -d`
  ni par `scripts/deploy.sh` si le service était arrêté ;
- `SYNC_ENABLED=false` par défaut : même démarré, il ne contacte aucune
  source ;
- même image que `web`, commande `python manage.py sync_scheduler`
  (échéances distinctes par source, verrou PostgreSQL contre les
  chevauchements) ; le service web ne dépend pas de lui ;
- seul service à recevoir `NETBOX_TOKEN` et les URL d'intégration ;
- dépôt Git Oxidized monté **en lecture seule** :
  `${OXIDIZED_GIT_HOST_PATH}:/data/oxidized/configs.git:ro` ;
- système de fichiers en lecture seule (`read_only`, `/tmp` en tmpfs),
  `no-new-privileges`, `APP_ENV=production` et `DEMO_MODE=false` imposés ;
- `host.docker.internal` résolu vers l'hôte (NetBox port 8000,
  Oxidized port 8888).

Ce déploiement modifie `docker-compose.yml` : `--allow-compose-change`
est requis, après examen local du différentiel.

### Activation et contrôle de la synchronisation continue

Procédure de production à exécuter uniquement après autorisation, validation locale et déploiement de la version cible via le script prévu. Aucun accès à la VM n’est nécessaire pour les simulations unitaires locales. Le véritable `./scripts/deploy.sh --dry-run` utilise SSH.

1. Dans `/home/oxidized/config-portal` sur la VM, renseigner les valeurs autorisées de NETBOX_URL, NETBOX_TOKEN en lecture seule, OXIDIZED_URL, OXIDIZED_GIT_HOST_PATH. Vérifier la lecture du dépôt pour l’UID 10001. Conserver le montage en lecture seule. Ne jamais afficher le fichier .env. Utiliser un éditeur local protégé pour définir les lignes suivantes.

```dotenv
SYNC_ENABLED=false
NETBOX_SYNC_INTERVAL_SECONDS=600
OXIDIZED_SYNC_INTERVAL_SECONDS=120
GIT_SYNC_INTERVAL_SECONDS=120
```

2. Vérifier le modèle Compose, l’image déjà déployée et la connexion aux sources en simulation. Ne pas lancer la commande ponctuelle si une synchronisation est déjà en cours.

```bash
cd /home/oxidized/config-portal
docker compose --profile sync --profile reader config --quiet
docker compose exec -T web python manage.py migrate --check
docker compose --profile sync run --rm --no-deps -T sync python manage.py check_portal_data
docker compose --profile sync run --rm --no-deps -T sync python manage.py sync_network --dry-run
```

3. Après examen du rapport et autorisation d’activation, passer uniquement SYNC_ENABLED à true dans .env. Appliquer les paramètres aux deux processus pendant une fenêtre approuvée. La recréation éventuelle du web affecte temporairement sa disponibilité. Cette activation explicite est distincte du déploiement de code. Le profil reader est indépendant.

```bash
docker compose --profile sync config --quiet
docker compose --profile sync up -d --no-build --no-deps --wait --wait-timeout 120 web sync
docker compose --profile sync ps web sync
docker compose --profile sync exec -T sync python manage.py shell -c 'from django.conf import settings as s; print(s.SYNC_ENABLED, s.NETBOX_SYNC_INTERVAL_SECONDS, s.OXIDIZED_SYNC_INTERVAL_SECONDS, s.GIT_SYNC_INTERVAL_SECONDS)'
docker compose exec -T web python manage.py shell -c 'from integrations.models import SourceState, SyncRun; print(list(SourceState.objects.values_list("source","last_status","last_attempt_at","last_success_at"))); print(list(SyncRun.objects.values_list("started_at","sources","status").order_by("-started_at")[:8]))'
```

4. Répéter la dernière commande après deux puis dix minutes, sans navigateur ouvert. Vérifier le passage Oxidized et Git, puis le cycle complet. Ne jamais utiliser `docker compose config` sans `--quiet`. En cas de désactivation explicitement demandée, remettre SYNC_ENABLED à false puis appliquer la commande de l’étape 3 uniquement aux services déjà en cours. Ne jamais lancer un profil arrêté pour le désactiver.

Pour un retour arrière, contrôler les fichiers optional, sync_enabled, previous_image_sync et previous_image_config-reader du point, selon les services alors actifs. Ne jamais copier l’image d’un autre service par hypothèse. Les tags individuels ont la forme config-portal-web:predeploy-<TS>-<service>. Restaurer les images et l’état du planificateur uniquement après validation de compatibilité du schéma, avec une surcharge Compose dédiée par service si les images différaient. La procédure de retour manuel ci-dessous reste applicable.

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
Toute suppression manuelle exige une autorisation distincte.
Ne jamais utiliser `docker system prune` ou `docker image prune -a`.
