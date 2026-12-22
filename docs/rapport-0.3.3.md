# NetInsight by Liquid IT v0.3.3

Travail local du 22 décembre 2026. La version de la VM indiquée par
l’exploitant est v0.3.2.1. Aucun accès à la VM ni aux sources de production.
Aucun déploiement, commit du projet, push ou tag. Les données des essais
proviennent de bases PostgreSQL temporaires et de dépôts Git fictifs.

## Résultats fonctionnels

- Les URL CSS, JS, Chart.js, favicon, sprite Lucide, connexion et comparateur
  utilisent la balise Django commune. Les polices référencées dans la feuille
  de style passent par le manifeste en production. Le symbole de marque de
  l’interface utilise le sprite. Le fichier logo-mark.svg n’est référencé
  par aucun gabarit. Le cache privé HTML et les requêtes du tableau de bord
  restent indépendants du versionnement.
- Le service sync lit les métadonnées Junos après rapprochement des versions.
  La preuve est indépendante de la décision humaine. Aucun compte Django
  ni aucune connexion réseau ne sont déduits du contenu.
- Dans l’exemple communiqué, 11 h 50 min 58 s UTC donne 12 h 50 min 58 s
  à Kinshasa. La détection à 13 h 04 min 37 s correspond à un délai de
  13 min 39 s. Ce calcul ne détermine pas l’auteur des 22 suppressions.
- Le journal associe heure, compte, statut et dossier de justification.
  Les profils distinguent les commits identifiés des confirmations.
  Le comparateur sépare l’en-tête et les différences sur contenu masqué.

## Captures sur configurations fictives

Rendus HTML produits avec le client de test Django, puis ouverts dans
Chrome local sans interface à 1 680 × 1 140. Les graphiques de confirmations
restent vides car ces exemples ne possèdent aucune validation.

| Écran | Clair | Sombre |
|---|---|---|
| Journal | [Ouvrir](captures/v0.3.3/journal-clair.png) | [Ouvrir](captures/v0.3.3/journal-sombre.png) |
| Fiche intervenant | [Ouvrir](captures/v0.3.3/profil-clair.png) | [Ouvrir](captures/v0.3.3/profil-sombre.png) |
| Comparateur | [Ouvrir](captures/v0.3.3/comparateur-clair.png) | [Ouvrir](captures/v0.3.3/comparateur-sombre.png) |

## Migration et vérifications

Plan `migrate --plan` examiné avant application. La migration Django
`audit.0003_operator_suggested_alter_changeattribution_level_and_more`
ajoute le marqueur de nom suggéré, les choix de niveau et de source et
la table des observations. Pas de migration de contenu. Application sur
la base de développement et contrôle `migrate --check` réussis. Aucune
réanalyse sur le jeu de démonstration existant.

**295 tests réussis en 168,999 secondes** avec `./scripts/test.sh --no-build`
sur l’image locale existante. La première relance interrompue n’entre pas
dans ce bilan. Validation Compose, exclusion des secrets suivis par Git,
contrôle Django et recherche de migrations manquantes réussis. Les dix
tests ciblés de `audit.test_discovery` et `core.test_static` ont également
réussi séparément après le dernier renforcement du contrôle des identifiants.
Les tests ciblés recoupent la suite complète. `git diff --check` est propre.

Les contrôles couvrent la stabilité des URL, le remplacement d’un fichier,
l’empreinte de secours, le manifeste, gzip, le cache immutable et le
no-store HTML. Ils exercent les profils, le CSV, la simulation sans écriture,
la réexécution, le renommage, les conflits, les en-têtes falsifiés dans le
corps du fichier et la synchronisation incrémentale sur sources fictives.

## Limites

- Seul le format UTC Junos en première ligne est reconnu. Les autres
  constructeurs et variantes nécessitent des exemples vérifiés. Une ligne
  falsifiée à l’emplacement exact ne peut pas être authentifiée par ce texte.
- Un compte technique atypique peut échapper à la détection. Les noms sont
  suggérés, modifiables depuis l’administration Django habilitée. Les courriels
  restent des identifiants. Les comptes ne prouvent pas l’identité physique.
- Le délai emploie la date du commit Git de collecte. Aucun rapprochement
  individuel des lignes ni estimation de durée de session. Les totaux hors
  en-tête concernent uniquement les lignes visibles après masquage.
- Aucun volume réel ni temps de réanalyse en production mesuré. Les captures
  documentent le rendu de bureau. Le service de lecture distant réel et
  le comportement sur la VM restent à valider.
- Avertissement existant Django Axes `axes.W006` concernant les paramètres
  de verrouillage. Les tests sans collecte préalable signalent aussi
  l’absence de /app/staticfiles. La collecte de test utilise un répertoire
  temporaire. La validation Compose avec valeurs fictives avertit de
  l’absence de DJANGO_ALLOWED_HOSTS et DJANGO_TIME_ZONE.

## Commandes pour une opération ultérieure autorisée

Ces commandes n’ont pas été exécutées en production. Lorsque la révision
sera disponible et le déploiement explicitement autorisé, respecter les
[conditions du déploiement](deployment.md), notamment celles concernant
les services sync et config-reader déjà actifs. Depuis le poste local,
exécuter la simulation et examiner son résultat avant le déploiement.

```bash
./scripts/deploy.sh --dry-run
./scripts/deploy.sh
```

Après validation du déploiement et des migrations, depuis le répertoire
du projet sur la VM, utiliser le service sync autorisé. Examiner le bilan
de simulation avant toute écriture. La commande ciblée est facultative.

```bash
docker compose exec web python manage.py migrate --check
docker compose --profile sync run --rm --no-deps sync python manage.py backfill_attributions --dry-run
docker compose --profile sync run --rm --no-deps sync python manage.py backfill_attributions --device NOM
docker compose --profile sync run --rm --no-deps sync python manage.py backfill_attributions
```

Voir la [procédure de reprise](synchronisation.md#réanalyse-des-attributions),
les [règles](attribution.md), les [droits](permissions.md) et les
[protections](security.md).
