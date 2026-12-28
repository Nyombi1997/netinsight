# NetInsight by Liquid IT · Rapport local v0.4.0

23 décembre 2026. Référence Git `b4de380` et tag `v0.3.3`. Les changements
restent dans le dossier de travail, sans commit, tag supplémentaire, push
ni déploiement. Aucun accès à la VM, aux sources réseau ou aux équipements.

## Travaux et comparaison avec la maquette

La navigation latérale remplace le menu horizontal. Sur ordinateur elle
occupe entre 230 et 250 px, ou 68 px une fois réduite. Le profil reste en
bas. Sur mobile, un bouton ouvre le volet et la touche Échap ou un clic
extérieur le ferme. Les commandes de recherche et de notifications
restent en haut. Ctrl + K donne accès à la recherche.

La vue d’ensemble reprend les cinq indicateurs sans carte, le filet
horizontal, la courbe bleue pleine largeur et les cinq colonnes du
tableau de référence. Les chiffres et le tracé proviennent de la
démonstration PostgreSQL existante. Le taux conserve l’arrondi du serveur.
L’indication Démo, les actions d’actualisation, de filtrage, de plein
écran et de lecture tabulaire restent visibles. Le point ambre et la
mention « À vérifier » signalent ici l’ancienneté des données.

Le sélecteur de la courbe propose les couples période et granularité
déjà calculés par le serveur. Changer de granularité sélectionne aussi
la période indiquée. Ouvrir la ligne de synchronisation pour consulter
les tentatives, réussites et durées disponibles par source. Les erreurs
restent génériques pour éviter d’exposer des détails internes.

La connexion, les listes et les fiches utilisent les mêmes couleurs,
contrôles, états et espacements. Le comparateur conserve ses deux modes
et une signalisation par signes et fonds discrets. Le [guide graphique](design-system.md)
décrit les règles pour les prochains écrans.

## Fonctions conservées

- Permissions serveur et périmètres, authentification, Axes, sessions, CSRF et audit.
- Recherche globale, notifications, pagination, tri, filtres URL, choix de colonnes et exports existants.
- Inventaire, sites, régions, anomalies, sauvegardes, collectes, versions et chronologie.
- Recherche dans les configurations autorisées, masquage côté serveur, comparaisons, navigation et recherche dans les écarts.
- Détection Git, dernier commit Junos, source et confiance, noms suggérés, délais, conflits, décisions manuelles, justifications et validations.
- Intervenants, connexions réseau et portail, comptes, paramètres et synchronisations.
- Analyses secondaires et actualisation des indicateurs. Les intégrations, règles métier, sauvegardes et mécanismes de déploiement restent inchangés.

## Vérifications techniques

| Vérification | Résultat |
| --- | --- |
| `./scripts/build-assets.sh` | Compilation réussie, 114 icônes locales |
| `./scripts/test.sh` | 321 tests Django réussis le 28 décembre, dont le contrôle du mode clair |
| Django system check | Aucune erreur, avertissement préexistant `axes.W006` |
| `makemigrations --check --dry-run` | Aucun changement détecté |
| `python3 scripts/tests/deploy.py` | 27 simulations réussies, relancées le 28 décembre |
| `git diff --check` | Aucune anomalie |

Axes conserve le verrouillage par identifiant. La limitation complémentaire
au proxy reste à vérifier avant ouverture, comme indiqué dans le
[guide de sécurité](security.md). Les essais locaux utilisent les fichiers
sources de développement. WhiteNoise signale l’absence du dossier
collecté `/app/staticfiles/` pendant certains tests.

Les nouveaux tests Django couvrent les liens de navigation par permission,
les cinq indicateurs et le rafraîchissement, ainsi que la non-divulgation
du message interne d’une source en erreur. Une passe intermédiaire a
détecté la disparition du libellé « Non identifiée ». Il est rétabli
dans l’infobulle sans modifier le test existant.

Aucune migration, nouvelle variable d’environnement ou dépendance
supplémentaire. Le contrôle Compose peut signaler des variables absentes
dans le contexte de validation fictif. La compilation signale une base
Browserslist ancienne. Les dépendances restent celles du dépôt.

## Contrôle dans Google Chrome

Contrôles locaux sur `127.0.0.1:8095` avec Chrome sans interface et le
protocole DevTools. Les sessions des trois profils ont été ouvertes par le
client de test Django. La connexion par formulaire et les refus d’accès
sont couverts par la suite Django. Les parcours de capture détaillés ont
été effectués avec les droits administrateur.

Les dimensions contrôlées en pixels CSS sont 1920 × 1080, 1600 × 900,
1440 × 900, 1366 × 768, 1024 × 768, 768 × 1024, 390 × 844 et 360 × 800.
Les premières passes ont permis de corriger le sélecteur mobile tronqué,
les mots coupés dans le journal et une URL de test construite avec une
version sans équipement associé.

Contrôle du rendu clair avec Chrome configuré en mode sombre, sans
exception JavaScript ni réponse HTTP en erreur. Aucun dépassement de la
largeur du document dans les relevés sur les pages principales. Les
captures de bureau sont en 1440 × 900 et celles du volet fermé sur mobile
en 390 × 844. La comparaison visuelle a porté en particulier sur les
proportions de la barre, les alignements du tableau, les contrastes,
les signes du comparateur et la densité des listes.

Contrôles positifs pour la suppression des anciennes préférences de thème et la persistance du menu réduit après
rechargement, le retour du focus après Échap, la fermeture par clic
extérieur, Ctrl + K, le rafraîchissement manuel et la vue tabulaire.
Les raccourcis 24 h, 12 mois et 30 jours ont appliqué la période attendue.
La recherche d’inventaire a conservé le filtre et mis à jour l’URL et
le lien CSV. Le retrait individuel de filtre est disponible dans les
listes et sur le tableau de bord.

Chrome a reçu les préférences `ni-theme=dark` et `theme=dark` avant le
chargement de chaque document. Le nettoyage conserve une clé témoin et
la préférence du menu réduit. La connexion Django utilise le même mode
clair. Les gabarits de verrouillage et d’erreur 403, 404 et 500 ont été
rendus directement dans Chrome sans provoquer d’incident ni de verrouillage.

Sur les cinq fonds de la charte, les rapports de contraste minimaux
sont de 16,58 pour les titres, 14,86 pour le texte principal, 5,97 pour
le texte secondaire et 5,00 pour le bleu. La touche Tab affiche un contour
bleu de 2 px sur les champs testés.

Chrome a chargé la feuille de style avec `?v=`. La recompilation à contenu
identique a conservé son horodatage. Les tests de `core.test_static` vérifient
le changement de version après modification, les empreintes du manifeste
WhiteNoise et le cache des ressources immuables.

### Passe complémentaire du 28 décembre 2026

Avec l’assombrissement automatique forcé de Chrome
(`WebContentsForceDark`), `color-scheme: light` ne suffisait pas : la
connexion, le tableau de bord et l’administration s’affichaient en sombre.
La déclaration `only light` corrige ce cas. Dans l’administration Django,
le titre du site (jaune sur blanc, contraste de 1,37) passe au bleu de la
charte et l’ombre interne des boutons de liste est retirée.

Contrôles sur une copie temporaire de la base, avec `DEBUG=False`, Chrome
en mode sombre forcé et les anciennes préférences enregistrées :

- 48 pages en 1440, 1024, 768 et 360 px, sans fond sombre, dégradé,
  débordement ni exception JavaScript. Hors les deux défauts corrigés
  ci-dessus, aucun texte visible mesuré sous les seuils de contraste AA.
- Verrouillage réel (429), refus 403 du profil Lecteur, pages 404 et 500.
- 65 images de chargement sur réseau ralenti, toutes claires.
- Menus, Ctrl + K, contour de focus, menu réduit et douze graphiques.

Les captures du tableau de bord (bureau, menu réduit, tablette et mobile)
ont été refaites à cette occasion.

## Performance

Les fichiers CSS, sprite et scripts de la vue d’ensemble, hors
bibliothèques tierces inchangées, passent de 137 885 à 129 937 octets.
La somme après compression gzip individuelle passe de 26 667 à 27 510
octets (+843). Ces tailles ne mesurent pas le trafic réel de WhiteNoise.
Le tableau de bord initialise un graphique, puis douze au total pour
l’administrateur après ouverture des analyses. Les données agrégées
restent envoyées au premier chargement. La lecture des durées ajoute
une requête groupée sur les étapes de la dernière exécution disponible.
Aucune comparaison chronométrée avec un serveur v0.3.3 identique.

## Captures

Avant la refonte, voir la [vue d’ensemble 0.3.1](captures/v0.3.1/admin-dashboard-light-1366.png),
le [journal 0.3.3](captures/v0.3.3/journal-clair.png),
la [fiche intervenant 0.3.3](captures/v0.3.3/profil-clair.png) et le
[comparateur 0.3.3](captures/v0.3.3/comparateur-clair.png).

Après la refonte, les captures utilisent les données fictives déjà
présentes. Les identités du portail et les dates de compte ont été
anonymisées dans le navigateur pour les captures. Le journal d’audit
illustre l’état vide d’une recherche fictive. Les vues du comparateur
sont cadrées sur la section des écarts.

| Écran | Clair |
| --- | --- |
| Connexion | [Ouvrir](captures/v0.4.0/connexion-clair.png) |
| Vue d’ensemble | [Ouvrir](captures/v0.4.0/dashboard-clair.png) |
| Menu réduit | [Ouvrir](captures/v0.4.0/reduit-clair.png) |
| Tablette | [Ouvrir](captures/v0.4.0/tablette-clair.png) |
| Mobile | [Ouvrir](captures/v0.4.0/mobile-clair.png) |
| Inventaire | [Ouvrir](captures/v0.4.0/inventaire-clair.png) |
| Fiche équipement | [Ouvrir](captures/v0.4.0/fiche-clair.png) |
| Sauvegardes | [Ouvrir](captures/v0.4.0/sauvegardes-clair.png) |
| Configuration masquée | [Ouvrir](captures/v0.4.0/version-clair.png) |
| Historique des collectes | [Ouvrir](captures/v0.4.0/collectes-clair.png) |
| Versions | [Ouvrir](captures/v0.4.0/historique-clair.png) |
| Côte à côte | [Ouvrir](captures/v0.4.0/comparateur-clair.png) |
| Unifié | [Ouvrir](captures/v0.4.0/unifie-clair.png) |
| Changements | [Ouvrir](captures/v0.4.0/journal-clair.png) |
| Intervenants | [Ouvrir](captures/v0.4.0/intervenants-clair.png) |
| Fiche intervenant | [Ouvrir](captures/v0.4.0/intervenant-clair.png) |
| Analyse par zone | [Ouvrir](captures/v0.4.0/zones-clair.png) |
| Anomalies | [Ouvrir](captures/v0.4.0/anomalies-clair.png) |
| Justifications | [Ouvrir](captures/v0.4.0/audit-clair.png) |
| Journal d’audit | [Ouvrir](captures/v0.4.0/auditjournal-clair.png) |
| Administration | [Ouvrir](captures/v0.4.0/administration-clair.png) |

## Limites

Les contrôles ne constituent pas une certification WCAG 2.2 AA. Il reste
à évaluer la lecture assistée, le zoom et les appareils physiques.
Le contrôle de largeur porte sur les pages principales, sans couvrir
toutes les combinaisons de filtres, de textes longs et de droits unitaires.
Les tableaux complexes défilent dans leur conteneur. L’administration
technique Django conserve sa structure native avec des surcharges locales
pour imposer la palette claire et retirer le sélecteur.

## Lancement local

Depuis `~/projects/config-portal`, exécuter les commandes suivantes.

```sh
./scripts/build-assets.sh
./scripts/dev.sh
./scripts/test.sh
python3 scripts/tests/deploy.py
git diff --check
```

Ouvrir [NetInsight](http://127.0.0.1:8095/). Aucune réinitialisation
de la démonstration n’est nécessaire.

## Fichiers créés

- `docs/design-system.md`
- `docs/rapport-0.4.0.md`
- Les captures claires dans `docs/captures/v0.4.0/`, dont la vue tablette.
- `backend/static/css/admin.css` et `backend/static/js/storage-cleanup.js`
- `backend/templates/components/light.html`, `admin/base.html` et `admin/color_theme_toggle.html`

## Fichiers modifiés

- `AGENTS.md`
- `README.md`
- `backend/config/settings.py`
- `backend/core/context_processors.py`
- `backend/core/navigation.py`
- `backend/dashboard/tests.py`
- `backend/dashboard/views.py`
- `backend/static/css/app.css`
- `backend/static/img/icons.svg`
- `backend/static/js/app.js`
- `backend/static/js/auth.js`
- `backend/static/js/charts.js`
- `backend/static/js/dashboard.js`
- `backend/static/js/diff.js`
- Suppression de `backend/static/js/theme.js` et nettoyage par `storage-cleanup.js`
- `backend/templates/accounts/_auth_layout.html`
- `backend/templates/accounts/login.html`
- `backend/templates/accounts/user_form.html`
- `backend/templates/audit/reviews.html`
- `backend/templates/base.html`
- `backend/templates/components/chart_card.html`
- `backend/templates/configurations/_attribution.html`
- `backend/templates/configurations/_change_table.html`
- `backend/templates/configurations/change_detail.html`
- `backend/templates/configurations/tab_compare.html`
- `backend/templates/dashboard/_state.html`
- `backend/templates/dashboard/_summary.html`
- `backend/templates/dashboard/_tables.html`
- `backend/templates/dashboard/index.html`
- `backend/templates/devices/_layout.html`
- `backend/templates/devices/anomalies.html`
- `backend/templates/devices/tab_general.html`
- `docs/development.md`
- `docs/fonctionnalites.md`
- `frontend/src/app.css`
- `frontend/tailwind.config.js`
