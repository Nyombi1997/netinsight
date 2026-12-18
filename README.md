# Config Portal

Portail de supervision des sauvegardes et des changements de
configurations réseau, destiné à l'équipe NOC. Il exploite NetBox
(métadonnées des équipements), Oxidized (collectes) et Git
(historique des configurations).

Les règles de développement sont dans [AGENTS.md](AGENTS.md) :
à lire avant toute intervention.

## État actuel

Version de production : **v0.1.0** — version en développement local :
**v0.2.0** (moteur de synchronisation et mode démonstration, non déployée).

- Django 5.2, Python 3.13, PostgreSQL 17, Gunicorn, Docker Compose.
- Authentification obligatoire, CSRF, sessions de 30 minutes
  d'inactivité, verrouillage temporaire (15 minutes) après 5 échecs
  de connexion (django-axes).
- Modèles de données : régions, sites, constructeurs, modèles,
  équipements, sources Oxidized, collectes, correspondances, versions
  Git, statistiques, exécutions et anomalies de synchronisation
  ([docs/data-model.md](docs/data-model.md)).
- Moteur de synchronisation NetBox / Oxidized / Git en lecture seule :
  `python manage.py sync_network` (dry-run, sources sélectives,
  réimport complet, verrou, rapport) et règles de rapprochement
  ([docs/synchronisation.md](docs/synchronisation.md)).
- Mode démonstration local, fictif et reproductible :
  `./scripts/demo.sh` ([docs/demo.md](docs/demo.md)).
- Consultation des données importées dans Django Admin, en lecture seule.
- Service `sync` (toutes les 10 minutes) préparé dans Docker Compose,
  **non activé**.
- Tableau de bord minimal : la refonte graphique fera l'objet d'une
  intervention distincte.

## Structure

```
backend/                Projet Django (config/ + applications)
  accounts/             Authentification et profils
  audit/                Journalisation des événements
  configurations/       Versions et comparaisons
  core/                 Composants communs
  dashboard/            Indicateurs et graphiques
  devices/              Équipements
  integrations/         NetBox, Oxidized et Git
    services/           Connecteurs, rapprochement, moteur de synchronisation
    demo/               Jeu de données et dépôt Git de démonstration
    management/commands sync_network, sync_scheduler, seed_demo
  templates/            Gabarits Django
  static/               Ressources statiques locales
  var/                  Données locales générées (exclu de Git)
docker/Dockerfile       Image de l'application
docker-compose.yml      Production (VM, port 8090)
docker-compose.dev.yml  Développement local (port 8095)
.env.example            Modèle de configuration de production (sans secret)
.env.local.example      Modèle de configuration locale (sans secret)
scripts/                Scripts de développement et de déploiement
docs/                   Documentation détaillée
```

## Environnements

| | Local (développement) | Production (VM) |
|---|---|---|
| Emplacement | `/home/beni/projects/config-portal` | `oxidized@10.169.153.250:/home/oxidized/config-portal` |
| Compose | `docker-compose.dev.yml` | `docker-compose.yml` |
| Projet Compose | `config-portal-dev` | `config-portal` |
| Conteneurs | `config-portal-dev-web`, `config-portal-dev-db` (+ `config-portal-dev-sync`, profil `sync`) | `config-portal-web`, `config-portal-db` (+ `config-portal-sync`, profil `sync`, non activé) |
| Volume PostgreSQL | `config_portal_dev_postgres_data` | `config-portal_portal_postgres_data` |
| Secrets | `.env.local` (généré) | `.env` (sur la VM uniquement) |
| Serveur | `runserver` avec rechargement | Gunicorn |
| URL | http://127.0.0.1:8095/ | port 8090 sur la VM |

Les deux environnements sont indépendants. L'environnement local
n'accède à aucun service de production par défaut.

## Démarrage rapide (local)

```bash
./scripts/dev.sh            # démarre (crée .env.local et ses secrets au besoin)
./scripts/demo.sh           # données de démonstration fictives
./scripts/logs-dev.sh       # journaux
./scripts/test.sh           # vérifications et tests automatisés
./scripts/stop-dev.sh       # arrêt (données conservées)
```

Créer son administrateur local (mot de passe saisi de façon interactive) :

```bash
docker compose -f docker-compose.dev.yml --env-file .env.local \
    exec web python manage.py createsuperuser
```

Détails : [docs/development.md](docs/development.md).

## Synchronisation

```bash
python manage.py sync_network [--dry-run] [--source netbox|oxidized|git] [--full]
python manage.py sync_scheduler            # boucle (service sync)
python manage.py seed_demo                 # démonstration locale uniquement
```

Les sources ne sont jamais modifiées ; aucun équipement n'est supprimé
(archivage) ; une source indisponible conserve les dernières données
valides. Voir [docs/synchronisation.md](docs/synchronisation.md).

## Déploiement

Le déploiement vers la VM se fait uniquement sur demande explicite,
après des tests locaux réussis :

```bash
./scripts/deploy.sh --dry-run        # inspection et plan, aucune modification
./scripts/deploy.sh --ref v0.2.0     # déploiement d'un tag validé
```

Fonctionnement, sauvegardes et retour arrière :
[docs/deployment.md](docs/deployment.md).

## Sécurité

- Aucun secret dans le dépôt : `.env`, `.env.local` et `.env.*`
  sont exclus de Git (sauf les modèles `*.example`).
- Ne jamais copier le `.env` ni les données de production en local.
- Les configurations brutes ne sont jamais affichées ni enregistrées
  en base ; les variables Oxidized (`vars`) ne sont jamais lues.
- Le jeton NetBox est réservé au service de synchronisation : le service
  web ne le reçoit pas.
- Erreurs et journaux des intégrations nettoyés de toute information
  sensible.

## Points ouverts

- Verrouillage django-axes par identifiant seul : l'avertissement
  `axes.W006` recommande d'ajouter l'adresse IP. Choix à arbitrer
  (un verrouillage par IP peut bloquer toute l'équipe NOC derrière
  une même adresse).
- HTTPS de production à mettre en place (`SECURE_PROXY_SSL_HEADER`,
  `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, HSTS, proxy inverse).
- `backend/requirements.txt` utilise des plages de versions : prévoir
  un fichier de versions figées pour des constructions reproductibles.
- Aucun contrôle de santé (`healthcheck`) sur le service web de
  production.
- Profils Lecteur / Ingénieur / Administrateur et interface (Tailwind,
  Chart.js, Lucide) restent à développer.
- Synchronisation validée uniquement sur données fictives et simulations :
  activation en production à faire après un `--dry-run` sur la VM.
- Pas encore d'interface de validation manuelle des correspondances.
- Affichage masqué des configurations et comparaison des versions
  (profil Ingénieur) restent à développer.
