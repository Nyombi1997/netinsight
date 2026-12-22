# NetInsight by Liquid IT — vérification locale de la version 0.3.0

Le 21 décembre 2026, le répertoire contenait déjà une grande partie de
la phase 0.3.0, avec des fichiers modifiés et non suivis. Cette livraison
conserve ce travail. La liste des fichiers en fin de rapport décrit
l’écart global avec la révision Git locale, y compris ces contributions.

Le serveur de développement est accessible sur [le port 8095](http://127.0.0.1:8095/).
Les noms techniques restent inchangés. Aucun accès à la VM, aux équipements
ou aux services de production, aucun déploiement, commit ou push.

## Périmètre vérifié

| Lot | Résultat local |
|---|---|
| 1 | Navigation horizontale et menus adaptés aux permissions, identité NetInsight, thèmes, authentification, trois groupes Django et périmètres. Le rafraîchissement périodique ne prolonge plus la session. |
| 2 | Douze indicateurs issus des modèles, graphiques Chart.js, actualisation des panneaux, recherche dynamique dans l’inventaire, filtres, tri, pagination, colonnes et CSV. |
| 3 | Fiche à neuf onglets selon les droits, historique Git, comparaison automatique ou manuelle, deux modes d’affichage, numéros de lignes, recherche et masquage. Le sélecteur ne limite plus l’historique aux 500 dernières versions. |
| 4 | Journal du portail, traçabilité des consultations, déclaration et validation séparées, fenêtres de maintenance, statistiques des intervenants et preuves d’attribution. Les opérations sensibles sont refusées si l’audit obligatoire échoue. |
| 5 | Régions, sites, équipements, anomalies, gestion des comptes par profil, réglages, suivi de synchronisation et activité fictive reproductible. |
| 6 | Vérification PostgreSQL, recompilation des ressources locales, Chrome, tests de non-régression et documentation. |

La maquette blanche et bleue a guidé la barre de navigation, les cartes,
l’histogramme, l’anneau et le tableau d’activité. Les six cartes complémentaires
suivent les quatre lignes d’activité pour respecter l’ordre de la maquette.
La légende donne les pourcentages réels, dont 5,13 % d’échecs.
Les contrôles de filtres, d’actualisation et d’accès aux tableaux restent
disponibles. Le journal réseau distingue les événements d’équipement des
connexions à Django. Les historiques des intervenants ont chacun leur pagination. Le PDF a servi à organiser le suivi
des justifications (page 4), la recherche et les comparaisons (page 5),
ainsi que l’extension par département (pages 7 et 8). Le registre
de navigation ne publie que les modules accessibles. Aucune restauration
de configuration n’est proposée.

## Lecture des chiffres

Le parc local comprend 227 équipements NetBox et un équipement connu
uniquement d’Oxidized. Il y a donc **228 équipements actifs**. Parmi les
39 sources de collecte, 38 sont associées à un équipement. Une source
reste à rapprocher. Le taux est de **37 / 39 = 94,87 %** pour Oxidized,
avec deux échecs. Seuls **34** équipements ont le statut consolidé
« Succès ». Les autres statuts ne deviennent pas des échecs de collecte.

Le premier écran couvre 30 jours. Les cartes de 24 h et de 7 jours
sont glissantes. Le jeu de démonstration est ancré au 15 décembre 2026.
Pour parcourir les versions anciennes, sélectionner « Tout l’historique ».
L’actualisation relit les données du portail sans déclencher de collecte.

## Captures Chrome

Les images proviennent d’un serveur de test temporaire, avec un compte
fictif et une base PostgreSQL dédiée. Les essais ont porté sur 21 pages
à 1920 × 1080, 1366 × 768, 768 × 1024 et 390 × 844. Le dernier passage
n’a relevé aucun débordement horizontal du document, aucune exception
JavaScript et aucune erreur HTTP sur ces parcours. Les grands tableaux
conservent un défilement interne. Le test a aussi vérifié l’actualisation,
le filtrage dynamique, le passage en mode unifié et la recherche de
CLIENT-ALPHA, avec 11 lignes trouvées et aucun terme dans l’URL.
Un essai direct du lecteur WSGI sur le dépôt de démonstration local
a contrôlé le masquage des 39 fichiers présents. Le même terme y renvoie
13 lignes sur le dépôt entier, qui inclut aussi les historiques orphelins.
La recherche du pseudo-secret de démonstration ne donne aucun résultat.
La vue web restreint les chemins aux associations actives autorisées.
Ces essais ne constituent pas un audit complet d’accessibilité.

- Tableau de bord [1920](captures/ni-dashboard-1920.png), [1366](captures/ni-dashboard-1366.png), [tablette](captures/ni-dashboard-768.png) et [mobile](captures/ni-dashboard-390.png)
- [Inventaire](captures/ni-inventaire-1366.png), [fiche équipement](captures/ni-fiche-1366.png) et [zones](captures/ni-zones-1366.png)
- [Comparateur côte à côte](captures/ni-diff-split.png), [comparateur unifié](captures/ni-diff-unified.png) et [changements](captures/ni-journal-1366.png)
- [Audit](captures/ni-audit-1366.png), [intervenants](captures/ni-agents-1366.png) et [administration](captures/ni-administration-1366.png)

- [Connexion](captures/ni-connexion-1366.png), [profil](captures/ni-profil-1366.png) et [nouveau compte](captures/ni-creation-1366.png)
- [Configuration masquée](captures/ni-configuration-1366.png), [versions](captures/ni-versions-1366.png), [recherche mobile](captures/ni-recherche-390.png) et [comparateur mobile](captures/ni-comparateur-390.png)
- [Sauvegardes](captures/ni-sauvegardes-1366.png) et [anomalies](captures/ni-anomalies-1366.png)
- [Connexions réseau](captures/ni-reseau-1366.png), [fiche intervenant](captures/ni-agent-1366.png), [connexions au portail](captures/ni-portail-1366.png), [journal d’audit](captures/ni-actions-1366.png) et [fenêtres de maintenance](captures/ni-fenetres-1366.png)

La première comparaison visuelle a révélé un manque d’espace autour
des graphiques et des avatars sans initiales. Le second passage a suivi
la correction des espacements, des avatars et de la légende de l’anneau.
Les 33 captures sont disponibles dans [captures](captures/). Les essais
de mise en page ont utilisé le thème clair et un compte administrateur.
Les droits des autres profils sont vérifiés dans les tests Django.

## Base et migrations

Les six migrations de la phase existaient avant cette intervention.
Django les indique appliquées dans la base locale. Le plan était vide,
aucune migration supplémentaire n’a été générée. Les bases temporaires
de test les ont exécutées à partir de zéro.

| Migration | Effet |
|---|---|
| accounts.0001 | Profil et périmètre des comptes |
| devices.0002 | Permission d’export |
| configurations.0002 | Lien version-équipement, index et permissions |
| audit.0001 | Journal, sources, comptes réseau, intervenants, attributions, justifications, transitions et fenêtres |
| audit.0002 | Déclencheur PostgreSQL contre la modification ou la suppression de lignes du journal |
| core.0001 | Paramètres du portail |

## Contrôles et commandes

**260 tests réussis en 159,809 secondes** lors du dernier lancement de
`./scripts/test.sh --no-build`. Le suivi du terminal a été interrompu en cours de route. Le journal du conteneur Django a confirmé le résultat final OK, y compris les deux tests du journal réseau et de la pagination indépendante. Les 149 tests du dépôt initial ont été
retrouvés dans leurs fichiers d’origine. Le total inclut les tests déjà
présents dans le travail 0.3.0 non commité et les nouveaux tests de cette
intervention. Les contrôles Compose et Django ont abouti, et
`makemigrations --check --dry-run` ne détecte aucune modification.

Les trois profils sont présents dans la base de développement. La page
de connexion locale répond en HTTP 200. La compilation Tailwind locale
a produit la feuille CSS et le sprite de 111 icônes. Les vérifications
JavaScript avec Node et la vérification des espaces avec Git ont réussi.
L’image de développement existante a été réutilisée pour les tests.

```bash
./scripts/dev.sh --no-build
./scripts/demo.sh
./scripts/build-assets.sh
./scripts/test.sh --no-build
```

Sur une première installation, lancer `./scripts/dev.sh` pour construire
l’image. Le chargement de démonstration est facultatif sur une base déjà
alimentée. Pour mettre les profils à jour explicitement, utiliser
`docker compose -f docker-compose.dev.yml --env-file .env.local exec web python manage.py init_roles`.

## Limites et préparation de la production

- Le mode local utilise un dépôt Git fictif. Le lecteur distant a des
  tests de contrat. Le montage réel en lecture seule, les temps de réponse
  et le fonctionnement de bout en bout sur données réelles restent à vérifier.
- Tester les syntaxes de chaque famille d’équipement avant d’ouvrir les
  droits de lecture. Le masquage par règles peut écarter du texte légitime
  et ne garantit pas la détection de tout format propriétaire inconnu.
  Les comparaisons chargent deux versions en mémoire, 5 Mio maximum par
  version. Les recherches sont bornées et ne disposent pas d’index persistant.
- La gestion intégrée attribue les permissions par profil. Les permissions
  Django avancées restent dans l’administration technique. Les sélecteurs
  d’équipements et de versions chargent la liste autorisée complète.
  Prévoir une recherche paginée si les mesures sur le parc réel le justifient.
- Aucun collecteur AAA, Syslog, TACACS+ ou RADIUS n’est raccordé.
  L’activité fictive est réservée à la démonstration. Une session seule
  ne prouve pas l’identité de l’auteur. Les vrais horaires de maintenance
  et les sources de preuve doivent être validés par l’équipe NOC.
- Les tickets sont saisis manuellement. Jira, les règles de conformité
  opérationnelles, les coordonnées, les POP et les autres départements
  nécessitent leurs sources ou spécifications. Aucun score fictif.
- Préparer HTTPS, cookies sécurisés, HSTS, proxy de confiance et secrets
  du lecteur. Examiner l’avertissement axes.W006 sur le verrouillage par
  identifiant seul et les conditions d’accès derrière le proxy. Le stockage
  statique de test avertit que le répertoire collecté est absent. Le test
  de compilation du manifeste utilise un répertoire temporaire.
  Browserslist signale des données de navigateurs anciennes.
- Vérifier les sauvegardes, migrations et rattachements des versions lors
  de la prochaine synchronisation autorisée. Le déploiement futur est
  décrit dans [deployment.md](deployment.md). Aucune de ces opérations
  distantes n’a été lancée.

## Fichiers de la phase

### Fichiers modifiés (39)

- [.env.example](../.env.example)
- [.env.local.example](../.env.local.example)
- [README.md](../README.md)
- [backend/accounts/admin.py](../backend/accounts/admin.py)
- [backend/accounts/apps.py](../backend/accounts/apps.py)
- [backend/accounts/models.py](../backend/accounts/models.py)
- [backend/accounts/views.py](../backend/accounts/views.py)
- [backend/audit/admin.py](../backend/audit/admin.py)
- [backend/audit/apps.py](../backend/audit/apps.py)
- [backend/audit/models.py](../backend/audit/models.py)
- [backend/audit/tests.py](../backend/audit/tests.py)
- [backend/audit/views.py](../backend/audit/views.py)
- [backend/config/settings.py](../backend/config/settings.py)
- [backend/config/urls.py](../backend/config/urls.py)
- [backend/configurations/models.py](../backend/configurations/models.py)
- [backend/configurations/tests.py](../backend/configurations/tests.py)
- [backend/configurations/views.py](../backend/configurations/views.py)
- [backend/core/models.py](../backend/core/models.py)
- [backend/core/security.py](../backend/core/security.py)
- [backend/core/views.py](../backend/core/views.py)
- [backend/dashboard/tests.py](../backend/dashboard/tests.py)
- [backend/dashboard/views.py](../backend/dashboard/views.py)
- [backend/devices/models.py](../backend/devices/models.py)
- [backend/devices/tests.py](../backend/devices/tests.py)
- [backend/devices/views.py](../backend/devices/views.py)
- [backend/integrations/demo/dataset.py](../backend/integrations/demo/dataset.py)
- [backend/integrations/management/commands/seed_demo.py](../backend/integrations/management/commands/seed_demo.py)
- [backend/integrations/services/consolidation.py](../backend/integrations/services/consolidation.py)
- [backend/integrations/services/sync.py](../backend/integrations/services/sync.py)
- [backend/integrations/views.py](../backend/integrations/views.py)
- [backend/templates/accounts/lockout.html](../backend/templates/accounts/lockout.html)
- [backend/templates/accounts/login.html](../backend/templates/accounts/login.html)
- [backend/templates/dashboard/index.html](../backend/templates/dashboard/index.html)
- [docker-compose.dev.yml](../docker-compose.dev.yml)
- [docker-compose.yml](../docker-compose.yml)
- [docs/data-model.md](../docs/data-model.md)
- [docs/demo.md](../docs/demo.md)
- [docs/deployment.md](../docs/deployment.md)
- [docs/development.md](../docs/development.md)

### Fichiers ajoutés (175)

- [backend/accounts/forms.py](../backend/accounts/forms.py)
- [backend/accounts/management/__init__.py](../backend/accounts/management/__init__.py)
- [backend/accounts/management/commands/__init__.py](../backend/accounts/management/commands/__init__.py)
- [backend/accounts/management/commands/init_roles.py](../backend/accounts/management/commands/init_roles.py)
- [backend/accounts/migrations/0001_initial.py](../backend/accounts/migrations/0001_initial.py)
- [backend/accounts/roles.py](../backend/accounts/roles.py)
- [backend/accounts/test_roles.py](../backend/accounts/test_roles.py)
- [backend/accounts/urls.py](../backend/accounts/urls.py)
- [backend/audit/attribution.py](../backend/audit/attribution.py)
- [backend/audit/compliance.py](../backend/audit/compliance.py)
- [backend/audit/forms.py](../backend/audit/forms.py)
- [backend/audit/migrations/0001_initial.py](../backend/audit/migrations/0001_initial.py)
- [backend/audit/migrations/0002_auditevent_immutable.py](../backend/audit/migrations/0002_auditevent_immutable.py)
- [backend/audit/reviews.py](../backend/audit/reviews.py)
- [backend/audit/services.py](../backend/audit/services.py)
- [backend/audit/signals.py](../backend/audit/signals.py)
- [backend/audit/test_compliance.py](../backend/audit/test_compliance.py)
- [backend/audit/urls.py](../backend/audit/urls.py)
- [backend/configurations/diff.py](../backend/configurations/diff.py)
- [backend/configurations/gitreader.py](../backend/configurations/gitreader.py)
- [backend/configurations/masking.py](../backend/configurations/masking.py)
- [backend/configurations/migrations/0002_alter_configversion_options_configversion_device_and_more.py](../backend/configurations/migrations/0002_alter_configversion_options_configversion_device_and_more.py)
- [backend/configurations/queries.py](../backend/configurations/queries.py)
- [backend/configurations/reader.py](../backend/configurations/reader.py)
- [backend/configurations/reader_service.py](../backend/configurations/reader_service.py)
- [backend/configurations/readercore.py](../backend/configurations/readercore.py)
- [backend/configurations/urls.py](../backend/configurations/urls.py)
- [backend/core/context_processors.py](../backend/core/context_processors.py)
- [backend/core/forms.py](../backend/core/forms.py)
- [backend/core/listing.py](../backend/core/listing.py)
- [backend/core/management/__init__.py](../backend/core/management/__init__.py)
- [backend/core/management/commands/__init__.py](../backend/core/management/commands/__init__.py)
- [backend/core/middleware.py](../backend/core/middleware.py)
- [backend/core/migrations/0001_initial.py](../backend/core/migrations/0001_initial.py)
- [backend/core/navigation.py](../backend/core/navigation.py)
- [backend/core/permissions.py](../backend/core/permissions.py)
- [backend/core/templatetags/__init__.py](../backend/core/templatetags/__init__.py)
- [backend/core/templatetags/portal.py](../backend/core/templatetags/portal.py)
- [backend/core/test_runner.py](../backend/core/test_runner.py)
- [backend/core/test_static.py](../backend/core/test_static.py)
- [backend/core/testing.py](../backend/core/testing.py)
- [backend/core/urls.py](../backend/core/urls.py)
- [backend/core/worktime.py](../backend/core/worktime.py)
- [backend/dashboard/charts.py](../backend/dashboard/charts.py)
- [backend/dashboard/metrics.py](../backend/dashboard/metrics.py)
- [backend/devices/migrations/0002_alter_device_options.py](../backend/devices/migrations/0002_alter_device_options.py)
- [backend/devices/urls.py](../backend/devices/urls.py)
- [backend/integrations/demo/activity.py](../backend/integrations/demo/activity.py)
- [backend/integrations/urls.py](../backend/integrations/urls.py)
- [backend/static/css/app.css](../backend/static/css/app.css)
- [backend/static/fonts/LICENSE-Inter.txt](../backend/static/fonts/LICENSE-Inter.txt)
- [backend/static/fonts/inter-latin-ext-wght-normal.woff2](../backend/static/fonts/inter-latin-ext-wght-normal.woff2)
- [backend/static/fonts/inter-latin-wght-normal.woff2](../backend/static/fonts/inter-latin-wght-normal.woff2)
- [backend/static/img/LICENSE-lucide.txt](../backend/static/img/LICENSE-lucide.txt)
- [backend/static/img/favicon.svg](../backend/static/img/favicon.svg)
- [backend/static/img/icons.svg](../backend/static/img/icons.svg)
- [backend/static/img/logo-mark.svg](../backend/static/img/logo-mark.svg)
- [backend/static/js/app.js](../backend/static/js/app.js)
- [backend/static/js/charts.js](../backend/static/js/charts.js)
- [backend/static/js/dashboard.js](../backend/static/js/dashboard.js)
- [backend/static/js/diff.js](../backend/static/js/diff.js)
- [backend/static/js/theme.js](../backend/static/js/theme.js)
- [backend/static/vendor/LICENSE-chartjs.md](../backend/static/vendor/LICENSE-chartjs.md)
- [backend/static/vendor/chart.umd.min.js](../backend/static/vendor/chart.umd.min.js)
- [backend/templates/403.html](../backend/templates/403.html)
- [backend/templates/404.html](../backend/templates/404.html)
- [backend/templates/500.html](../backend/templates/500.html)
- [backend/templates/accounts/_auth_layout.html](../backend/templates/accounts/_auth_layout.html)
- [backend/templates/accounts/_form_fields.html](../backend/templates/accounts/_form_fields.html)
- [backend/templates/accounts/password_change.html](../backend/templates/accounts/password_change.html)
- [backend/templates/accounts/profile.html](../backend/templates/accounts/profile.html)
- [backend/templates/accounts/user_activity.html](../backend/templates/accounts/user_activity.html)
- [backend/templates/accounts/user_form.html](../backend/templates/accounts/user_form.html)
- [backend/templates/accounts/user_password.html](../backend/templates/accounts/user_password.html)
- [backend/templates/accounts/users.html](../backend/templates/accounts/users.html)
- [backend/templates/audit/_event_filters.html](../backend/templates/audit/_event_filters.html)
- [backend/templates/audit/_event_table.html](../backend/templates/audit/_event_table.html)
- [backend/templates/audit/connections.html](../backend/templates/audit/connections.html)
- [backend/templates/audit/journal.html](../backend/templates/audit/journal.html)
- [backend/templates/audit/network.html](../backend/templates/audit/network.html)
- [backend/templates/audit/operator_detail.html](../backend/templates/audit/operator_detail.html)
- [backend/templates/audit/operators.html](../backend/templates/audit/operators.html)
- [backend/templates/audit/reviews.html](../backend/templates/audit/reviews.html)
- [backend/templates/audit/window_form.html](../backend/templates/audit/window_form.html)
- [backend/templates/audit/windows.html](../backend/templates/audit/windows.html)
- [backend/templates/base.html](../backend/templates/base.html)
- [backend/templates/base_minimal.html](../backend/templates/base_minimal.html)
- [backend/templates/components/chart_card.html](../backend/templates/components/chart_card.html)
- [backend/templates/components/device_filter.html](../backend/templates/components/device_filter.html)
- [backend/templates/components/empty.html](../backend/templates/components/empty.html)
- [backend/templates/components/kpi.html](../backend/templates/components/kpi.html)
- [backend/templates/components/page_header.html](../backend/templates/components/page_header.html)
- [backend/templates/components/pagination.html](../backend/templates/components/pagination.html)
- [backend/templates/components/period_filter.html](../backend/templates/components/period_filter.html)
- [backend/templates/configurations/_attribution.html](../backend/templates/configurations/_attribution.html)
- [backend/templates/configurations/_change_table.html](../backend/templates/configurations/_change_table.html)
- [backend/templates/configurations/_code.html](../backend/templates/configurations/_code.html)
- [backend/templates/configurations/_reader_status.html](../backend/templates/configurations/_reader_status.html)
- [backend/templates/configurations/_review.html](../backend/templates/configurations/_review.html)
- [backend/templates/configurations/_version_head.html](../backend/templates/configurations/_version_head.html)
- [backend/templates/configurations/change_detail.html](../backend/templates/configurations/change_detail.html)
- [backend/templates/configurations/changes.html](../backend/templates/configurations/changes.html)
- [backend/templates/configurations/search.html](../backend/templates/configurations/search.html)
- [backend/templates/configurations/tab_compare.html](../backend/templates/configurations/tab_compare.html)
- [backend/templates/configurations/tab_configuration.html](../backend/templates/configurations/tab_configuration.html)
- [backend/templates/configurations/tab_versions.html](../backend/templates/configurations/tab_versions.html)
- [backend/templates/configurations/version.html](../backend/templates/configurations/version.html)
- [backend/templates/core/search.html](../backend/templates/core/search.html)
- [backend/templates/core/settings.html](../backend/templates/core/settings.html)
- [backend/templates/dashboard/_collections.html](../backend/templates/dashboard/_collections.html)
- [backend/templates/dashboard/_hours.html](../backend/templates/dashboard/_hours.html)
- [backend/templates/dashboard/_secondary.html](../backend/templates/dashboard/_secondary.html)
- [backend/templates/dashboard/_state.html](../backend/templates/dashboard/_state.html)
- [backend/templates/dashboard/_summary.html](../backend/templates/dashboard/_summary.html)
- [backend/templates/dashboard/_tables.html](../backend/templates/dashboard/_tables.html)
- [backend/templates/dashboard/no_role.html](../backend/templates/dashboard/no_role.html)
- [backend/templates/devices/_anomaly_table.html](../backend/templates/devices/_anomaly_table.html)
- [backend/templates/devices/_layout.html](../backend/templates/devices/_layout.html)
- [backend/templates/devices/_zone_table.html](../backend/templates/devices/_zone_table.html)
- [backend/templates/devices/anomalies.html](../backend/templates/devices/anomalies.html)
- [backend/templates/devices/backups.html](../backend/templates/devices/backups.html)
- [backend/templates/devices/list.html](../backend/templates/devices/list.html)
- [backend/templates/devices/tab_anomalies.html](../backend/templates/devices/tab_anomalies.html)
- [backend/templates/devices/tab_changements.html](../backend/templates/devices/tab_changements.html)
- [backend/templates/devices/tab_connexions.html](../backend/templates/devices/tab_connexions.html)
- [backend/templates/devices/tab_general.html](../backend/templates/devices/tab_general.html)
- [backend/templates/devices/tab_intervenants.html](../backend/templates/devices/tab_intervenants.html)
- [backend/templates/devices/tab_sauvegardes.html](../backend/templates/devices/tab_sauvegardes.html)
- [backend/templates/devices/zone_region.html](../backend/templates/devices/zone_region.html)
- [backend/templates/devices/zone_site.html](../backend/templates/devices/zone_site.html)
- [backend/templates/devices/zones.html](../backend/templates/devices/zones.html)
- [backend/templates/integrations/_sources.html](../backend/templates/integrations/_sources.html)
- [backend/templates/integrations/run_detail.html](../backend/templates/integrations/run_detail.html)
- [backend/templates/integrations/runs.html](../backend/templates/integrations/runs.html)
- [docs/captures/ni-actions-1366.png](../docs/captures/ni-actions-1366.png)
- [docs/captures/ni-administration-1366.png](../docs/captures/ni-administration-1366.png)
- [docs/captures/ni-agent-1366.png](../docs/captures/ni-agent-1366.png)
- [docs/captures/ni-agents-1366.png](../docs/captures/ni-agents-1366.png)
- [docs/captures/ni-anomalies-1366.png](../docs/captures/ni-anomalies-1366.png)
- [docs/captures/ni-audit-1366.png](../docs/captures/ni-audit-1366.png)
- [docs/captures/ni-comparateur-1366.png](../docs/captures/ni-comparateur-1366.png)
- [docs/captures/ni-comparateur-1920.png](../docs/captures/ni-comparateur-1920.png)
- [docs/captures/ni-comparateur-390.png](../docs/captures/ni-comparateur-390.png)
- [docs/captures/ni-comparateur-768.png](../docs/captures/ni-comparateur-768.png)
- [docs/captures/ni-configuration-1366.png](../docs/captures/ni-configuration-1366.png)
- [docs/captures/ni-connexion-1366.png](../docs/captures/ni-connexion-1366.png)
- [docs/captures/ni-connexion-1920.png](../docs/captures/ni-connexion-1920.png)
- [docs/captures/ni-connexion-390.png](../docs/captures/ni-connexion-390.png)
- [docs/captures/ni-connexion-768.png](../docs/captures/ni-connexion-768.png)
- [docs/captures/ni-creation-1366.png](../docs/captures/ni-creation-1366.png)
- [docs/captures/ni-dashboard-1366.png](../docs/captures/ni-dashboard-1366.png)
- [docs/captures/ni-dashboard-1920.png](../docs/captures/ni-dashboard-1920.png)
- [docs/captures/ni-dashboard-390.png](../docs/captures/ni-dashboard-390.png)
- [docs/captures/ni-dashboard-768.png](../docs/captures/ni-dashboard-768.png)
- [docs/captures/ni-diff-split.png](../docs/captures/ni-diff-split.png)
- [docs/captures/ni-diff-unified.png](../docs/captures/ni-diff-unified.png)
- [docs/captures/ni-fenetres-1366.png](../docs/captures/ni-fenetres-1366.png)
- [docs/captures/ni-fiche-1366.png](../docs/captures/ni-fiche-1366.png)
- [docs/captures/ni-inventaire-1366.png](../docs/captures/ni-inventaire-1366.png)
- [docs/captures/ni-journal-1366.png](../docs/captures/ni-journal-1366.png)
- [docs/captures/ni-portail-1366.png](../docs/captures/ni-portail-1366.png)
- [docs/captures/ni-profil-1366.png](../docs/captures/ni-profil-1366.png)
- [docs/captures/ni-recherche-390.png](../docs/captures/ni-recherche-390.png)
- [docs/captures/ni-reseau-1366.png](../docs/captures/ni-reseau-1366.png)
- [docs/captures/ni-sauvegardes-1366.png](../docs/captures/ni-sauvegardes-1366.png)
- [docs/captures/ni-versions-1366.png](../docs/captures/ni-versions-1366.png)
- [docs/captures/ni-zones-1366.png](../docs/captures/ni-zones-1366.png)
- [docs/fonctionnalites.md](../docs/fonctionnalites.md)
- [docs/rapport-0.3.0.md](../docs/rapport-0.3.0.md)
- [frontend/package-lock.json](../frontend/package-lock.json)
- [frontend/package.json](../frontend/package.json)
- [frontend/scripts/build.mjs](../frontend/scripts/build.mjs)
- [frontend/src/app.css](../frontend/src/app.css)
- [frontend/tailwind.config.js](../frontend/tailwind.config.js)
- [scripts/build-assets.sh](../scripts/build-assets.sh)
