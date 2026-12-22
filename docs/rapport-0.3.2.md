# NetInsight by Liquid IT 0.3.2 — rapport local du 22 décembre 2026

**288 tests réussis. La production reste à valider.** Aucun SSH, appel
aux sources réelles, déploiement, commit ou push. Le jeu de démonstration
du poste est resté en place. Aucune refonte graphique. Les changements
Git préexistants, dont de nombreux fichiers non suivis, sont conservés.

## 1. Protections examinées

Lecture des consignes, du README, des rapports 0.3.0 et 0.3.1 et examen
de la documentation fonctionnelle, de synchronisation, du modèle de données
et du déploiement. Contrôle du code Django, des deux fichiers Compose,
du Dockerfile, des scripts et des services Git.

- Authentification obligatoire, CSRF, mots de passe de 12 caractères
  minimum, fermeture de session et verrouillage après cinq échecs.
  La mise à jour automatique du tableau de bord et les notifications
  sont déjà exclues du renouvellement de la session inchangée.
- Profils, vérifications des objets, permissions des onglets, exports
  CSV, filtres de sites et régions. Voir la [matrice](permissions.md).
- Configurations lues à la demande, historique de métadonnées en base,
  comparaison et résumé après masquage, recherche POST. Pas de nouveau
  champ de configuration, ni de stockage de contenu brut.
- Signaux de connexion réussie, échec, verrouillage et déconnexion.
  Traces des consultations, comparaisons, recherches, exports, comptes,
  profils, justifications et décisions. Les états avant et après de
  l’utilisateur permettent de retrouver une désactivation. Lecture seule
  dans l’administration et déclencheur PostgreSQL sur le journal.
- PostgreSQL non publié, web sur la boucle locale, services optionnels
  sans port publié, aucun socket Docker ni mode privilégié. Dépôt absent
  du web de production. Les deux montages Git sont en lecture seule.

## 2. Corrections

- Masquage étendu aux variantes de clés, jetons, PPP et empreintes.
  Refus des blocs PEM incohérents, syntaxes multilignes douteuses, URL
  à risque et encodages invalides. Deuxième passage sur les documents
  et extraits du lecteur distant. Aucun droit de révélation.
- Chemins Git validés de manière commune, références de synchronisation
  resserrées, protocoles de transport désactivés pour les commandes Git,
  erreurs sans stderr, limite de taille revérifiée et recherche à un fil.
- Réponses dynamiques privées et non stockables, cookies locaux distincts,
  filtrage des en-têtes transmis selon l’adresse du relais immédiat,
  préparation Secure et CSRF. Expiration des sessions à la sauvegarde
  d’un compte désactivé, y compris après réactivation.
- Réduction des informations libres dans l’audit et les erreurs HTTP.
  Traçage de refus géographiques et de comparaisons invalides, distinction
  entre une restitution réussie et une lecture bloquée.
- Refus de la démonstration hors développement explicite. Contrôle des
  données marquées fictives au démarrage de production. DEBUG forcé à
  faux en production. SYNC_ENABLED reste faux par défaut.
- Réseau interne dédié au lecteur, suppression des capacités Linux des
  processus applicatifs, limites du lecteur, refus de créer un chemin
  hôte manquant. Sondes web et lecteur, conservation des volumes.
- Verrou Python complet et contrôle du verrou npm existant. Déploiement
  conditionné aux ressources compilées, contrôle des services optionnels,
  migrations et collecte statique, attente des sondes et vérifications
  HTTP. Le retour arrière nécessite une décision de compatibilité.

## 3. Fichiers concernés par cette intervention

Les chemins suivants identifient les zones éditées indépendamment des
différences cumulées des versions antérieures.

| Domaine | Fichiers |
|---|---|
| Configuration | `.env.example`, `.env.local.example`, `backend/config/{settings,urls}.py` |
| Sécurité commune | `backend/core/{environment,health,middleware,security,test_hardening}.py`, `backend/core/management/commands/check_portal_data.py` |
| Comptes et audit | `backend/accounts/apps.py`, `backend/audit/{services,signals}.py`, `backend/devices/views.py` |
| Configurations | `backend/configurations/{gitreader,masking,reader,reader_service,views,tests}.py` |
| Synchronisation | `backend/integrations/services/gitrepo.py`, `backend/integrations/management/commands/sync_scheduler.py` |
| Images et exécution | `docker/Dockerfile`, `docker-compose.yml`, `docker-compose.dev.yml`, `backend/start.sh`, `backend/requirements.lock` |
| Scripts | `scripts/test.sh`, `scripts/deploy.sh`, `scripts/lib/release.sh` |
| Guides | `README.md`, `docs/{security,permissions,production-checklist,deployment,rapport-0.3.2}.md` |

Les ressources sous `backend/static/` ont été recompilées avec le script
frontend existant. Aucun changement du modèle Django ni migration nouvelle.

## 4. Résultats des essais

Copies de travail isolées sous /tmp, noms de projets, images et réseaux
distincts, PostgreSQL en mémoire et dépôts synthétiques. Seuls les
conteneurs créés pour les essais ont été arrêtés. Les scripts de test
ont utilisé une copie du Compose de développement adaptée à cet isolement.
Le Compose de production a été validé silencieusement avec variables
fictives et les deux profils. Les essais de démarrage ont également
isolé les réseaux, supprimé la publication de ports et substitué un
dépôt Git vide de laboratoire au chemin de production.

| Contrôle exécuté | Résultat |
|---|---|
| Première série | 282 tests, 2 échecs et 3 erreurs. Correction de la détection d’un suffixe de valeur et de la fermeture des chaînes multilignes |
| Série intermédiaire | 284 réussites en 176,269 s |
| Série finale `./scripts/test.sh --no-build` après construction séparée | **288 réussites en 171,901 s**, dont les 275 tests antérieurs et 13 supplémentaires |
| Permissions, CSRF, sessions, audit, profils, masquage, Git, démonstration | Inclus dans la suite. Marqueurs aléatoires sur documents, réponses du lecteur, HTML, recherche, notifications, tableau de bord et détails d’audit |
| Django | `check`, `makemigrations --check --dry-run`, plan et application sur base fictive, `migrate --check` et contrôle des données réussis |
| Docker | Image construite hors réseau avec le Dockerfile et la base applicative locale via PORTAL_BASE. `pip check` et comparaison des 17 paquets au verrou réussis |
| Frontend | Compilation réussie, 117 icônes, 75 paquets installés concordent avec le verrou, syntaxe JavaScript et `collectstatic` vérifiées |
| Interface | Rendu des vues par Django. Vérification HTTP de la connexion et de ses ressources, puis Chrome sur copie locale du HTML sans jeton CSRF à 390 et 1440 px. Grille CSS, largeur et bouton du champ mot de passe fonctionnels |
| Sondes et isolation | PostgreSQL, lecteur et web sains. UID non root et montage Git en lecture seule vérifiés. Live et ready HTTP 200, connexion 200, tableau de bord anonyme 302. Indisponibilité SQL simulée avec ready 503 et live 200 |
| Répétition de mise à jour | Exécution des fonctions communes de migration et démarrage de `scripts/lib/release.sh`. Validation du plan, migration, démarrage Gunicorn et contrôles HTTP réussis |
| Retour arrière des données | Sauvegarde `pg_dump -Fc` avant migration, lecture du catalogue, restauration transactionnelle dans une autre base vide. Ligne témoin récupérée et schéma antérieur vérifié |
| Dépôt et scripts | `git diff --check`, syntaxe Bash, exclusions des fichiers d’environnement et recherche ciblée de formats de clés et jetons sans détection. Ce contrôle ne couvre pas tout l’historique |

Versions constatées dans le laboratoire : Python 3.13.18, Django 5.2.20,
Axes 8.3.1, Gunicorn 25.3.0, psycopg 3.3.10, GitPython 3.2.1,
Git 2.47.3 et PostgreSQL 17.12. Détails dans le [guide](security.md)
et les verrous.

## 5. Avertissements résolus ou expliqués

Les deux exécutions de `manage.py check --deploy` ont utilisé des
paramètres de production fictifs. Les alertes security.W010 et W016
observées en HTTP disparaissent quand PORTAL_HTTPS est actif. Le dossier
staticfiles absent dans certains tests Django correspond au stockage
simplifié du lanceur. La collecte réelle et le service des fichiers
compilés ont été vérifiés séparément. La sonde de disponibilité du
lecteur a détecté des droits insuffisants sur le dépôt fictif créé avec
un umask restrictif. Seule la traversée du dépôt temporaire et de son
répertoire objects a été ajustée pour le test.

## 6. Risques résiduels et vérifications non exécutées

| Criticité | Situation et mesure requise |
|---|---|
| Bloquant avant mise en production | Reconstruction à froid interrompue à l’étape APT sans réseau. Refaire la construction depuis la base Python propre et vérifier les couches, les digests et les avis de sécurité avec des sources approuvées. La base locale réutilisée ne remplace pas cette qualification |
| Bloquant avant déploiement | Aucun appel au script distant, même en simulation. Transport SSH, contrôle de la VM, secrets, versions de départ, réseaux, restauration de l’ancienne image et compatibilité du vrai schéma restent à vérifier dans une fenêtre autorisée |
| Bloquant avant activation des sources | API, historique et syntaxes réelles non consultés sur instruction. Contrôler la volumétrie, les correspondances, le délai des diffs et le masquage avant accès |
| Élevée avant exposition | security.W004 et W008 conservés en HTTP et HTTPS simulé. Aucun certificat, HSTS ou redirection forcée. Tester les relais, le filtrage des en-têtes et TLS avant exposition. W010 et W016 subsistent en HTTP |
| Élevée | axes.W006 maintenu pour le verrouillage par identifiant sur IP partagée. Ajouter une limitation de débit adaptée au NOC. Le propriétaire PostgreSQL peut altérer le journal. Prévoir une conservation indépendante |
| Moyenne | Les tests de navigateur portent sur la connexion. Pas de parcours authentifié intégral dans Chrome, ni de charge à taille réelle. Le contrôle des sessions désactivées parcourt les sessions actives |
| Faible | Browserslist signale des données caniuse-lite anciennes. Actualiser dans une révision dédiée et vérifier le CSS |

## 7. Limites du masquage

Un secret dépourvu de syntaxe identifiable peut rester indétectable.
Les syntaxes propriétaires et scripts embarqués nécessitent une qualification
supplémentaire. Un document légitime peut être bloqué. Deux valeurs
masquées identiques peuvent rendre une modification invisible. La
présélection Git sur contenu brut peut influencer la durée d’une recherche.
Voir les règles et limites dans [security.md](security.md).

## 8. Prérequis de production

Suivre la [liste de contrôle](production-checklist.md). Obtenir les
autorisations, qualifier une image propre et une sauvegarde restaurable,
vérifier les paramètres à distance sans les recopier, contrôler les rôles
et les restrictions, puis prévoir une fenêtre pour les profils optionnels.

## 9. Raccordement aux données réelles

Après autorisation distincte, contrôler les contrats de données, simuler
chaque source en lecture seule, valider les correspondances, réaliser
un premier import manuel et rapprocher les résultats. Autoriser ensuite
la boucle périodique. Qualifier séparément les syntaxes avant d’ouvrir
le lecteur. Aucune de ces étapes réelles n’a été lancée.

## 10. Conditions de retour arrière

En cas d’échec des migrations, des sondes ou des autorisations, suspendre
la bascule. Conserver la base et les écritures récentes. Si le schéma
est incompatible, restaurer dans une nouvelle base, vérifier sa cohérence
et réconcilier les écarts avant de rétablir le code et l’image précédents.
La [procédure détaillée](deployment.md) exige l’accord de l’exploitation.
