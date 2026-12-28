# NetInsight by Liquid IT (Config Portal)

Plateforme de supervision des sauvegardes, d'analyse des changements de
configuration réseau et de traçabilité des interventions, destinée à
l'équipe NOC. Elle exploite NetBox (métadonnées des équipements),
Oxidized (collectes) et Git (historique des configurations).

« NetInsight by Liquid IT » est l'identité visuelle de l'application ;
les noms techniques (dépôt, répertoires, base, conteneurs, services)
restent `config-portal`.

Les règles de développement sont dans [AGENTS.md](AGENTS.md) :
à lire avant toute intervention.

## Capacités · v0.5.0

[Ouvrir les capacités en local](http://127.0.0.1:8095/capacites/) pour suivre les stocks et les mouvements. Une correspondance validée détermine le débit de référence de chaque service. La consommation reste indisponible. Consulter le [guide](docs/capacities.md), les [permissions](docs/permissions.md) et le [rapport de validation](docs/rapport-0.5.0.md).

Voir les [correctifs avant production](docs/rapport-correctifs-0.5.0.md) et la [procédure de synchronisation continue](docs/deployment.md#activation-et-contrôle-de-la-synchronisation-continue).

## Parcours de supervision

Le tableau de bord ouvre les listes filtrées. Sous **Intervenants**, le
journal [Connexions réseau](http://127.0.0.1:8095/connexions-reseau/)
réunit les événements d’accès aux équipements autorisés. Le journal
des connexions au portail se trouve dans **Audit**. Voir le
[guide fonctionnel](docs/fonctionnalites.md) pour les permissions et
les règles d’attribution.

## État actuel

La **v0.5.0** en développement local utilise exclusivement le [mode clair](docs/design-system.md), y compris dans l’administration Django. Elle est disponible pour validation locale sur [le port 8095](http://127.0.0.1:8095/).
La navigation latérale et la vue d’ensemble suivent le [système graphique](docs/design-system.md).
Les [services clients](docs/fonctionnalites.md#services-clients) (clients, débits, contrôles) sont lus à la demande dans les configurations masquées.

Voir le [rapport de validation](docs/rapport-0.4.0.md) et les [captures](docs/captures/v0.4.0/).
La dernière version signalée sur la VM était **v0.3.2.1**. La v0.3.3 reste la référence Git locale.
Elle versionne les ressources par fichier et exploite le dernier commit
Junos sans le confondre avec une attribution confirmée. Consulter les
[règles d’attribution](docs/attribution.md), la [réanalyse en lecture
seule](docs/synchronisation.md#réanalyse-des-attributions), le
[rapport 0.3.3](docs/rapport-0.3.3.md), la [politique de sécurité](docs/security.md),
la [matrice des permissions](docs/permissions.md) et la
[liste de contrôle de production](docs/production-checklist.md).
Les sondes publiques `/health/live/` et `/health/ready/` indiquent
respectivement la disponibilité du processus et de la base du portail.
Les connecteurs externes ne sont jamais interrogés par ces sondes.

Le [rapport 0.3.1](docs/rapport-0.3.1.md) décrit les contrôles et les limites.
Voir aussi les [captures](docs/captures/v0.3.1/), les
[règles des indicateurs](docs/fonctionnalites.md) et la
[démonstration locale](docs/demo.md). Une nouvelle démonstration utilise
l’heure courante. Une démonstration existante conserve sa référence.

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
- Service `sync` (NetBox 600 s, Oxidized et Git 120 s par défaut) préparé dans Docker Compose,
  **non activé**.
- **0.3.0** — interface NetInsight (navigation horizontale, mode clair et
  sombre, Tailwind compilé localement, Chart.js, icônes Lucide, police
  Inter locale, aucun CDN) et modules fonctionnels :
  tableau de bord filtrable, inventaire, fiche équipement à onglets,
  sauvegardes, anomalies, analyse par zone, journal des changements,
  comparateur de configurations masquées, recherche dans les
  configurations, changements à justifier, fenêtres de maintenance,
  intervenants, journal d'audit, connexions au portail, administration
  des comptes et paramètres
  ([docs/fonctionnalites.md](docs/fonctionnalites.md)).
- Profils Lecteur, Ingénieur et Administrateur (groupes Django,
  `python manage.py init_roles`), périmètre optionnel par région ou site.

Le [rapport de vérification locale de la 0.3.0](docs/rapport-0.3.0.md)
regroupe les résultats, les limites et les captures de la démonstration.

![Tableau de bord de démonstration](docs/captures/ni-dashboard-1366.png)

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
  static/               Ressources statiques locales (css/, fonts/, vendor/
                        et img/icons.svg sont générés par frontend/)
  var/                  Données locales générées (exclu de Git)
frontend/               Compilation locale Tailwind, police, Chart.js, icônes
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
| Conteneurs | `config-portal-dev-web`, `config-portal-dev-db` (+ `config-portal-dev-sync`, profil `sync`) | `config-portal-web`, `config-portal-db` (+ `config-portal-sync`, profil `sync`, et `config-portal-reader`, profil `reader`, non activés) |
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

Initialiser ou mettre à jour les profils (idempotent, exécuté aussi
automatiquement après chaque `migrate`) :

```bash
docker compose -f docker-compose.dev.yml --env-file .env.local \
    exec web python manage.py init_roles
```

Recompiler les ressources graphiques après modification d'un gabarit,
d'une classe Tailwind ou d'une icône :

```bash
./scripts/build-assets.sh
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
python3 scripts/tests/deploy.py    # simulations isolées sans réseau
./scripts/deploy.sh --dry-run       # inspection de la VM et plan
./scripts/deploy.sh                 # HEAD local validé, après accord
```

Le correctif 0.3.2.1 exige une vérification indépendante avant confirmation.
Pour la reprise contrôlée avec `--resume`, les sauvegardes et le retour arrière, voir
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
- Configurations : secrets masqués côté serveur avant affichage,
  comparaison et recherche par POST (Cisco, Juniper, Huawei, MikroTik, FortiOS,
  blocs PEM) ; restitution bloquée si un format sensible n'est pas
  reconnu ; seules les références Git enregistrées sont lues ; pages
  non mises en cache ; chaque consultation est journalisée.
- En production, le service web ne monte pas le dépôt Git : la lecture
  passe par le service interne `config-reader` (désactivé par défaut).
- Journal d'audit immuable (Django et déclencheur PostgreSQL) ; aucun
  mot de passe, jeton ni terme de recherche n'y est enregistré.
- En-têtes de sécurité : Content-Security-Policy sans script en ligne,
  Permissions-Policy, Cross-Origin-Opener-Policy.

## Points ouverts

- Verrouillage par identifiant maintenu pour le NOC. Compléter la protection
  par une limitation de débit au proxy avant ouverture (axes.W006).
- HTTPS préparé mais inactif. Valider le proxy, les cookies sécurisés et
  la stratégie de redirection et HSTS avant exposition.
- Les versions Python et frontend sont verrouillées. La reconstruction à froid
  de l’image nécessite des dépôts de paquets approuvés.
- Synchronisation validée uniquement sur données fictives et simulations :
  activation en production à faire après un `--dry-run` sur la VM.
- Pas encore d'interface de validation manuelle des correspondances.
- Intervenants : aucune source Syslog, TACACS+ ou RADIUS n'est
  raccordée ; les modèles, la corrélation et les écrans sont prêts, mais
  aucun collecteur n'est implémenté. Sans source, l'interface affiche
  « Source de journalisation non configurée ».
- Jira : non intégré (références de ticket saisies manuellement).
- Contrôles de conformité (page 4 du PDF) : architecture préparée,
  aucun contrôle ni score affiché.
- Carte géographique : en attente de coordonnées dans NetBox.
- Modules départementaux (Commercial, Finance, NOC, SOC…) : registre de
  modules prévu dans `core/navigation.py`, aucun module créé.
- Voir les limites détaillées dans
  [docs/fonctionnalites.md](docs/fonctionnalites.md#limites-connues).
