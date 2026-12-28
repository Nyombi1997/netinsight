# NetInsight v0.5.0 · Correctifs avant production

## Périmètre

Les changements sont locaux. Les données existantes, les fichiers d’environnement réels et les intégrations de production sont restés intacts. Les validations utilisent des bases PostgreSQL temporaires, des dépôts Git fictifs et des services simulés. Aucune commande SSH réelle, aucun déploiement, aucune publication Git. Aucun nouveau schéma de base n’est nécessaire pour ces correctifs. La migration initiale du module reste nécessaire lors de sa première installation.

## Synchronisation et reprise

Django, les exemples d’environnement et les deux fichiers Compose exposent trois intervalles indépendants. Les valeurs proposées sont 600 s pour NetBox et 120 s pour Oxidized et Git. La boucle reste désactivée par défaut. Une valeur historique explicite de SYNC_INTERVAL_MINUTES reste prioritaire sur les défauts pour les sources sans réglage en secondes.

La commande sync_scheduler utilise une horloge monotone et le moteur existant sous verrou consultatif PostgreSQL. Les étapes réussies sont conservées si une autre source est indisponible. La commande manuelle et la boucle utilisent le même verrou. Le rapprochement suit chaque groupe de sources. Une exécution lente peut décaler le passage suivant. Le processus reste indépendant des connexions web.

| Temps simulé en secondes | NetBox | Oxidized | Git |
| --- | --- | --- | --- |
| 0 | oui | oui | oui |
| 120 | — | oui | oui |
| 240 | — | oui | oui |
| 360 | — | oui | oui |
| 480 | — | oui | oui |
| 600 | oui | oui | oui |

Le test parcourt chaque seconde de 0 à 600 inclus et vérifie les six déclenchements. Un second test utilise des périodes de 60 et 75 secondes et une première tentative bloquée. Après la reprise à 10 secondes, les échéances se séparent à 70 et 85 secondes.

L’historique Git reste incrémental. Après Git et rapprochement réussis, la découverte des intervenants par en-têtes et les scans de capacité reprennent les versions manquantes. Le worker utilise le même lecteur masqué sur le montage en lecture seule, même si le lecteur du web est désactivé. Le test avec dépôt temporaire vérifie une version ajoutée et l’absence de nouvelle analyse Git sur le passage Oxidized seul. Les éléments invalides et doublons inhibent les retraits lors des collectes partielles détectées. Une liste tronquée mais syntaxiquement valide, sans taille de référence, reste une limite de la source.

## Actualisation et sessions

Les intervalles sont regroupés dans backend/static/js/polling.js. Les notifications et les derniers changements sont demandés toutes les 15 secondes. Le tableau de bord, ses graphiques, les capacités, les sauvegardes, les intervenants et l’audit utilisent 30 secondes. L’inventaire utilise 60 secondes. Le tableau de bord inclut les derniers changements lorsqu’il se rafraîchit. Une page ne démarre que ses tâches utiles. Les tâches sont suspendues en arrière-plan et une même tâche ne peut pas se chevaucher.

Les appels envoient un marqueur de lecture passive et un validateur HTTP propre à l’URL. Le serveur calcule la révision à partir des exécutions, versions et dates de mise à jour ainsi que du compte, des droits et du périmètre. Une réponse 304 évite les calculs métier et le rendu. Un changement de créneau force une réévaluation, chaque minute sur le tableau de bord et toutes les cinq minutes ailleurs. Ce mécanisme peut donc relire des données inchangées. Les pages de listes renvoient leur HTML quand une mise à jour est nécessaire. Seules les zones de résultats sont remplacées. Les graphiques inchangés restent montés.

SESSION_SAVE_EVERY_REQUEST reste actif pour la navigation humaine. PortalSessionMiddleware intercepte les routes de lecture périodique et les GET marqués avant toute sauvegarde de session ou émission d’un cookie de session. L’activité des touches, clics, gestes tactiles et de la molette dans un onglet visible passe par un POST protégé par CSRF, limité à un signal toutes les 15 secondes. Aucun minuteur de présence. Ce signal représente les interactions constatées par le navigateur, sans constituer une preuve d’identité.

Le test partage le même cookie entre deux clients. Chacun interroge une route différente toutes les 15 secondes pendant 30 min 30 s. La date en base reste inchangée et les lectures sont redirigées vers la connexion à partir de la trentième minute. Une interaction à la minute 29 renouvelle la session des deux onglets, qui expire à nouveau après l’arrêt des interactions. Un POST sans CSRF est refusé.

## Mesures locales

Chaque ligne compare une requête initiale et une seconde avec If-None-Match à heure simulée constante. Mesures du client Django, hors navigateur, en-têtes et compression, sur une base de test sans inventaire réel. Les totaux incluent l’authentification. Les neuf premières mesures utilisent un superutilisateur. Le compte lecteur inclut la vérification des droits standard.

| Vue | SQL 200 | SQL 304 | Octets du corps 200 | Octets du corps 304 |
| --- | ---: | ---: | ---: | ---: |
| Tableau de bord | 30 | 3 | 23 632 | 0 |
| Derniers changements | 4 | 3 | 1 051 | 0 |
| Capacités | 16 | 3 | 9 695 | 0 |
| Notifications | 10 | 3 | 25 | 0 |
| Inventaire | 9 | 3 | 20 882 | 0 |
| Sauvegardes | 7 | 3 | 17 349 | 0 |
| Intervenants | 19 | 3 | 26 059 | 0 |
| Journal d’audit | 5 | 3 | 19 584 | 0 |
| Changements | 13 | 3 | 21 481 | 0 |
| Tableau de bord lecteur | 33 | 6 | 23 632 | 0 |

Le test JavaScript active artificiellement les neuf tâches ensemble. En une minute, il compte 21 appels dont 12 conditionnels, puis aucun pendant une minute masquée. Ce total agrégé ne correspond pas au trafic d’une page individuelle. Les statistiques SQL ne représentent pas le coût de lecture de chaque table. Sur un grand historique, surveiller les agrégations de dates de revue et d’attribution.

## Fiabilité des capacités

La synthèse distingue références configurées confirmées, débits techniques incertains, services et observations exclus, versions non interprétées et deux dénominateurs de couverture. Le stock confirmé ne représente pas nécessairement toute la capacité du réseau. Aucun trafic mesuré n’est inventé.

La réconciliation distingue ajouts commerciaux, retraits, suspensions, réactivations, états initiaux, corrections de couverture et entrées ou sorties du périmètre. Un écart inexpliqué reste visible. Les tests couvrent les deux routeurs redondants, la migration sans double comptage, la modification partagée, la perte de limite et la politique hiérarchique non interprétable. La zone observée est mémorisée dans les faits du point. Une ancienne version sans instantané ne permet pas de retrouver l’ancienne géographie. Une modification NetBox seule ne crée pas de version artificielle. Voir les [calculs détaillés](capacity-calculations.md).

## Supervision et déploiement

Le tableau de bord présente le statut de supervision et les trois dernières réussites séparément. Le menu détaillé conserve les tentatives, erreurs génériques et durées disponibles. Les paramètres d’activation doivent être appliqués au web comme au planificateur. Le statut affiché ne remplace pas un contrôle de processus Docker.

Le script recense les services optionnels déjà actifs, conserve leurs images et le booléen du worker, vérifie les états et les images avant recréation, puis contrôle le lecteur et le worker indépendamment du web. Une connexion de maintenance prend les verrous de synchronisation et de capacité si sync est actif. Les vérifications sont répétées dans la validation indépendante. Un arrêt ou un écart d’image entraîne un échec explicite. Le retour arrière reste manuel. Le script ne démarre pas un profil initialement arrêté. Les scénarios de panne et de reprise sont simulés avec des exécutables de test hors réseau.

Les [commandes d’activation et de contrôle](deployment.md#activation-et-contrôle-de-la-synchronisation-continue) sont réservées à une intervention ultérieure autorisée. Aucun essai de migration du service actif n’a été fait sur la VM.

## Reproduction des contrôles

```bash
./scripts/test.sh --no-build
python scripts/tests/deploy.py
node scripts/tests/polling.mjs
bash -n scripts/deploy.sh
bash -n scripts/lib/release.sh
for script in app dashboard polling capacities; do node --check "backend/static/js/$script.js"; done
git diff --check
```

Les 32 simulations de déploiement ont réussi. Elles couvrent les services absents, le lecteur seul, sync seul, les deux services présents, les deux états de la boucle, le verrou indisponible, l’image périmée détectée à la validation indépendante et les pannes de sauvegarde, migration ou contrôle. La conservation du point de restauration et le retour manuel simulé restent testés.

Le test JavaScript des fréquences, de la suspension et des validateurs a réussi. Chrome local a chargé les rendus fictifs du tableau de bord aux largeurs 390, 768 et 1 440 px, de l’inventaire à 820 px et des capacités à 390 et 1 280 px. Vérification du premier lien au clavier, préférence sombre et ancien thème mémorisé. Le thème calculé est resté clair, sans débordement horizontal du document ni erreur JavaScript lors du déclenchement simulé des minuteurs. Les réponses de cette vérification étaient des rendus Django locaux servis par une doublure HTTP. Les tests Django vérifient séparément les sessions, autorisations et réponses conditionnelles. Les autres pages n’ont pas fait l’objet d’un parcours interactif complet.

Les premières exécutions ont révélé la disparition de la mention « À vérifier » sur le tableau de bord et une interruption trop stricte en cas de ligne NetBox invalide. La mention a été rétablie. L’import conserve les mises à jour valides tout en interdisant l’archivage sur ce passage.

### Bilan final

Les 390 tests Django ont réussi en 162,530 s avec l’image de développement locale existante. La validation Compose, la vérification des exclusions Git et le contrôle des migrations ont réussi. Aucune migration manquante. L’avertissement préexistant axes.W006 sur les paramètres du verrouillage demeure. La politique de connexion est inchangée. Le scénario de 300 versions et 6 000 observations fictives a pris 4,316 s pour le traitement et 0,937 s pour la vue générale. Ces valeurs ne mesurent ni les accès au dépôt réel ni la charge sur la VM.

Les contrôles de syntaxe Bash, de syntaxe JavaScript et git diff --check ont réussi. Aucun service de production n’a été contacté. Une répétition autorisée avec les véritables services Docker reste nécessaire avant la mise en production.
