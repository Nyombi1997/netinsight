# NetInsight by Liquid IT · 0.3.1

Vérification locale du 21 décembre 2026 sur le poste de développement.
La copie de travail contenait déjà 39 fichiers suivis modifiés et de nombreux
fichiers non suivis de la 0.3.0. Les captures précédentes restent disponibles.
Aucune connexion à la VM ni à un équipement, aucun déploiement, commit ou push
du projet. Le dépôt de démonstration existant n’a pas été renouvelé.

## Fonctionnalités et règles métier

- Le tableau de bord conserve la navigation horizontale et les cartes compactes.
  Les infobulles sont accessibles au clavier. Le détail distingue le dernier
  état connu et les événements de la période. Les liens d’activité conservent
  les critères de parc. Les graphiques proposent un tableau et le plein écran.
- Les intervalles de temps suivent Africa/Kinshasa. Aujourd’hui et 24 h utilisent
  des heures civiles, 7 et 30 jours des dates locales, 90 jours des groupes
  de sept dates, 12 mois des mois calendaires. Plusieurs barres peuvent
  représenter des intervalles partiels.
- La démonstration crée une chronologie relative à la première exécution.
  L’ancrage et le calendrier existants sont réutilisés. Le renouvellement
  explicite exige le développement local et une confirmation écrite.
  Seul le refus de remplacement a été testé. Les autres essais ont utilisé
  des dépôts neufs temporaires.
- Le journal regroupe les filtres secondaires, permet de retirer les critères
  et ouvre les détails au clic. L’export CSV filtré est protégé par permissions
  et journalisé. Le lecteur ne peut pas exporter ni ouvrir les configurations
  ou le comparateur par URL directe.
- Le résumé du comparateur classe les directives masquées reconnues. Il ne
  rapproche des champs que dans un contexte d’interface unique. Il ne
  déduit aucun état implicite des lignes absentes. Aucun service IA externe
  ni stockage de configuration brute.
- La fiche équipement complète les dates et volumes par une chronologie
  filtrable et des raccourcis selon le profil. La fiche intervenant sépare
  les confirmations des corrélations et propose des graphiques par date,
  zone, équipement, type et heure. Aucun score individuel.
- La connexion ajoute une illustration SVG locale, un contrôle de visibilité
  et un état de soumission. Les règles Django de session, CSRF et verrouillage
  restent inchangées.

### Lecture de la démonstration

| Observation | Calcul ou périmètre |
|---|---|
| 228 actifs | 227 dans NetBox et 1 connu seulement d’Oxidized |
| 38 associés | Équipements actifs associés à Oxidized sur 39 nœuds présents |
| 190 non supervisés | 228 actifs moins 38 associés |
| 94,87 % de réussite | 37 derniers succès divisés par 37 succès et 2 échecs |
| 34 succès consolidés | Équipements dont le rapprochement permet le statut Succès |
| 36 avec sauvegarde dans Git | Équipements actifs distincts ayant une version accessible autre qu’une suppression |
| 9 anomalies ouvertes | Incluent des cas de rapprochement et 2 historiques orphelins. Le détail des correspondances signale 1 cas à vérifier |

Les populations se recoupent. La couverture utilise le nombre d’équipements
NetBox supervisés divisé par le parc NetBox actif. Les indicateurs sans
dénominateur ou sans première réussite de la source affichent une indisponibilité.
Les formules et bornes sont détaillées dans [fonctionnalites.md](fonctionnalites.md).

### Attribution et conservation

Une commande générique ou une connexion unique ne donne qu’une corrélation.
Les comptes contradictoires imposent une vérification. Les confirmations
automatiques de démonstration exigent un événement identifié pour le fichier,
le commit et l’équipement dans la fenêtre de temps. La date d’une commande
simplement corrélée ne renseigne plus l’heure réelle. Un auteur Git ne vaut
jamais identité humaine. Un recalcul exclut les validations manuelles,
y compris au moment de la mise à jour.

Aucun changement de modèle ou de migration pour cette phase. Les migrations
antérieures restent nécessaires. Les anciennes confirmations automatiques
déjà persistées ne sont pas réécrites au chargement des pages. Il faut les
réexaminer avant usage opérationnel.

## Vérifications exécutées

- Compilation locale avec `./scripts/build-assets.sh` et vérification de
  syntaxe JavaScript. Le premier passage sur 260 tests a détecté l’absence
  de l’icône eye avant compilation. Le sprite régénéré contient 117 icônes.
- `./scripts/test.sh --no-build` a validé Compose, les exclusions Git,
  les contrôles Django et la détection des migrations manquantes. Résultat
  final sur PostgreSQL temporaire **275 tests réussis en 150,986 s**.
  L’image locale existante a été utilisée avec le code du poste monté.
- Les 260 cas précédents sont conservés. Le cas portant sur une commande
  unique attend désormais une corrélation, une heure inconnue et une preuve
  conservée. Les 15 cas supplémentaires couvrent notamment les conflits de
  comptes, les agrégations et liens, la chronologie, les exports, le masquage,
  les contextes ambigus, les dates et la protection du dépôt fictif.
- Chrome sans interface graphique a visité les parcours accessibles des
  trois profils en clair et sombre aux formats 1920×1080, 1366×768,
  1024×768, 768×1024, 390×844 et 360×800. La première passe a détecté
  deux dépassements transitoires de largeur. Après correction des conteneurs
  de graphiques, la seconde a contrôlé 636 combinaisons de vues et de formats
  sans dépassement global mesuré, erreur HTTP ni exception JavaScript.
  Les contrôles portent sur le chargement et la largeur de page. La revue
  visuelle manuelle concerne une sélection de [captures](captures/v0.3.1/).
  Les modifications ultérieures de tableaux ont fait l’objet de vérifications
  ciblées. Le tri croissant des zones, la copie effective d’une IP et les deux
  critères du journal filtré ont été vérifiés sur une nouvelle instance.
- Interactions contrôlées dans Chrome, dont affichage du mot de passe,
  notifications, actualisation, données tabulaires, filtre sans ticket,
  infobulle, changement de mode de comparaison, recherche, navigation
  entre blocs, plein écran et clic sur une ligne. L’annulation de la
  confirmation a été simulée sans soumettre de suppression.

## Mesures de performance

Mesures locales avec CaptureQueriesContext sur la fonction build_dashboard
pour un administrateur et la période par défaut, hors rendu des gabarits,
tables complémentaires et réseau. La consolidation des comptages du parc,
des fenêtres glissantes et des anomalies a réduit le nombre de requêtes
à chaud de 31 à 26. Le dernier relevé de cette série donne 29 requêtes
à froid en 378,9 ms puis 26 en 184,3 ms, 180,0 ms et 169,0 ms.
Un second jeu temporaire a donné 29 requêtes en 350,5 ms puis 26 en
111,7 ms, 112,0 ms et 131,8 ms. Ces mesures courtes ne démontrent pas de gain de latence en production.
Le tableau de bord interroge PostgreSQL sans lire les contenus Git.

Dans Chrome, le délai avant le premier octet pour le tableau de bord
était de 332 ms pour l’administrateur, 274 ms pour l’ingénieur et 512 ms
pour le lecteur. Mesures ponctuelles sous charge locale variable.

## Limites et précautions

- Le résumé est partiel et dépend de la syntaxe. Les valeurs masquées
  identiques sont indiscernables. Les descriptions, ACL et routes ne sont
  pas interprétées comme une intention métier.
- Aucun collecteur réel TACACS+, Syslog ou RADIUS n’est raccordé. Les
  preuves directes réelles et la saisie d’une validation humaine nécessitent
  un flux documenté avant toute confirmation automatique réelle.
- La chronologie présente les 50 derniers événements observés par filtre.
  Une tentative entre deux synchronisations peut manquer. La présence
  d’une version en base ne garantit pas la disponibilité du lecteur Git.
- Les listes complètes de zones et d’intervenants utilisent un tri local.
  Les exports sont limités à l’inventaire et au journal. Toutes les petites
  tables de consultation ne disposent pas de l’ensemble des commandes de
  tri, pagination, choix de colonnes et export. La matrice ne constitue
  pas un audit d’accessibilité exhaustif ni une validation sur mobiles physiques.
- Avertissements à examiner avant production, dont django-axes W006
  pour le verrouillage par compte, variables de validation Compose non
  renseignées, répertoire staticfiles absent du conteneur de test et
  données Browserslist à actualiser. Le test collectstatic a réussi.
  Vérifier les paramètres de production, HTTPS, la séparation des bases,
  les droits des profils et le montage Git en lecture seule. Toute mise
  en production nécessite une demande explicite et une simulation préalable.
