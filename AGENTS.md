# CONFIG PORTAL — Instructions de développement

## Objectif

Développer un portail professionnel de supervision des
sauvegardes et des changements de configurations réseau.

Le portail exploite NetBox, Oxidized et Git.

## Architecture

- Python et Django
- PostgreSQL indépendant
- Django Templates
- Tailwind CSS
- Chart.js
- Lucide Icons
- GitPython
- Gunicorn
- Docker Compose
- Port applicatif 8090
- Interface en français
- Fuseau horaire Africa/Kinshasa
- Stockage des dates en UTC

## Infrastructure existante

- NetBox accessible sur le port 8000
- Oxidized accessible sur le port 8888
- Dépôt Git Oxidized :
  /home/oxidized/oxidized/config/configs.git
- Serveur Ubuntu
- Projet situé dans /home/oxidized/config-portal

## Protection de l'existant

- Ne jamais modifier les configurations des équipements.
- Ne jamais se connecter directement aux équipements.
- Ne jamais modifier la base PostgreSQL de NetBox.
- Ne jamais modifier les fichiers Oxidized.
- Ne jamais modifier le dépôt Git Oxidized.
- Monter le dépôt Git exclusivement en lecture seule.
- Ne jamais effectuer de push, checkout ou reset sur ce dépôt.
- Ne jamais arrêter les conteneurs existants.
- Ne jamais modifier les réseaux Docker existants sans validation.
- Ne jamais exécuter docker system prune.
- Ne jamais supprimer de volumes ou de données sans autorisation.

## Sécurité

- Authentification obligatoire.
- Protection CSRF.
- Sessions expirant après 30 minutes d'inactivité.
- Verrouillage temporaire après 5 échecs de connexion.
- Contrôle des permissions côté serveur.
- Aucun secret dans le code source.
- Aucun secret dans les journaux.
- Aucun secret dans les réponses destinées au navigateur.
- Variables confidentielles dans .env.
- Fichier .env exclu de Git.
- Ne jamais afficher les configurations brutes.
- Masquer les secrets avant affichage et comparaison.
- Ne jamais désactiver les protections Django pour contourner une erreur.
- Prévoir HTTPS pour la production.

## Profils

### Lecteur
- Consultation du tableau de bord.
- Consultation de la liste des équipements.
- Consultation des statistiques.
- Aucun accès au contenu des configurations.
- Aucun accès aux différences de configuration.

### Ingénieur
- Tous les droits du lecteur.
- Consultation des configurations masquées.
- Consultation des versions.
- Comparaison des versions.
- Sauvegarde forcée uniquement après activation explicite
  de cette fonctionnalité et journalisation.

### Administrateur
- Tous les droits de l'ingénieur.
- Gestion des utilisateurs.
- Gestion des profils.
- Consultation des journaux d'audit.

## Synchronisation

- Planificateur indépendant des navigateurs, désactivé par défaut. NetBox toutes les 600 secondes, Oxidized et Git toutes les 120 secondes, intervalles configurables séparément.
- Centraliser les actualisations dans static/js/polling.js. Toute requête automatique doit préserver l’expiration de la session. Tester deux onglets pendant plus de 30 minutes simulées.
- NetBox fournit les métadonnées des équipements.
- Oxidized fournit les résultats des collectes.
- Git fournit l'historique des changements.
- Ne jamais supprimer automatiquement un équipement absent.
- Conserver les historiques des équipements retirés.
- Gérer les équipements renommés.
- Distinguer dernière tentative et dernière sauvegarde réussie.
- Éviter les doublons lors des synchronisations.
- Ne pas importer les variables sensibles d'Oxidized.
- Ne pas enregistrer les configurations brutes en base.
- Prévoir des délais maximum pour les requêtes API.
- Une indisponibilité externe ne doit pas rendre
  le portail inaccessible.

## Interface graphique

La direction validée en v0.4.0 est décrite dans docs/design-system.md.
Consulter ce document avant toute évolution de l’interface. Réutiliser les
composants Django et les variables de frontend/src/app.css. Conserver les
fonds neutres, les séparateurs horizontaux, les KPI sans carte et les
contours de focus visibles. Proscrire ombres, dégradés, bordures colorées
décoratives et survols en relief. Vérifier au clavier et dans un navigateur
réel les largeurs mobile, tablette et bureau, y compris quand le système
préfère le mode sombre et que le navigateur mémorise un ancien thème.

- Design moderne et professionnel destiné à une équipe NOC.
- Navigation latérale rétractable.
- Interface responsive.
- Icônes Lucide uniquement.
- Aucun emoji dans l'interface.
- NetInsight utilise exclusivement le mode clair, administration Django
  comprise. Cette règle est permanente sauf instruction explicite contraire.
  Conserver `color-scheme: only light` dès le chargement (`only` bloque
  aussi l'assombrissement forcé du navigateur). Ne pas réintroduire
  de sélecteur, de détection système ni de variantes Tailwind `dark:`.
- Tableaux paginés, filtrables et triables.
- États de chargement et messages d'erreur explicites.
- Graphiques interactifs.
- Respecter les contrastes et l'accessibilité.
- Utiliser des ressources locales pour le fonctionnement
  sur le réseau interne.

## Qualité du développement

- Lire AGENTS.md avant toute intervention.
- Examiner le code existant avant modification.
- Ne jamais supposer la structure des données externes.
- Utiliser les migrations Django.
- Écrire des tests automatisés.
- Tester les permissions et les accès interdits.
- Vérifier les migrations avant application.
- Documenter les nouvelles fonctionnalités.
- Maintenir README.md à jour.
- Ne jamais annoncer un test réussi sans l'avoir exécuté.
- Signaler les limites et les erreurs restantes.

## Organisation des applications Django

- accounts : authentification et profils.
- dashboard : indicateurs et graphiques.
- devices : équipements.
- configurations : versions et comparaisons.
- integrations : NetBox, Oxidized et Git.
- audit : journalisation des événements.
- core : composants communs.

## Environnements et déploiement

- Le développement est effectué localement
  (poste Ubuntu, /home/beni/projects/config-portal).
- La VM 10.169.153.250 (/home/oxidized/config-portal)
  est un environnement de production.
- Aucun déploiement sans demande explicite de l'utilisateur.
- Aucun commit ni push sans demande explicite de l'utilisateur.
- Les tests sont exécutés localement avant tout déploiement
  (./scripts/test.sh).
- Les environnements local et production sont indépendants :
  base, conteneurs, volumes, réseaux et secrets distincts.
- Les futures fonctionnalités doivent être compatibles
  avec les deux environnements.
- Les données de production ne doivent jamais être copiées
  localement sans autorisation.
- Ne jamais récupérer le fichier .env de production.
- L'environnement local n'accède à aucun service de production
  par défaut (NetBox, Oxidized et Git désactivés dans .env.local).
- Le déploiement passe exclusivement par ./scripts/deploy.sh,
  précédé de ./scripts/deploy.sh --dry-run.
- Toute nouvelle variable d'environnement doit être ajoutée
  à .env.example et à .env.local.example, sans valeur secrète.
- Ne jamais exécuter "docker compose config" sans --quiet
  sur la production : la commande affiche les secrets.

## Commandes de référence

- Démarrage local : ./scripts/dev.sh
- Arrêt local : ./scripts/stop-dev.sh
- Journaux locaux : ./scripts/logs-dev.sh
- Tests locaux : ./scripts/test.sh
- Simulation de déploiement : ./scripts/deploy.sh --dry-run
- Documentation : README.md, docs/development.md,
  docs/deployment.md

## Capacités · v0.5.0

- Lire docs/capacities.md, docs/capacity-parsers.md et docs/capacity-calculations.md avant une évolution de capacities.
- Passer par configurations.reader.read_version. Ne persister ni description libre ni contenu brut.
- Conserver les débits en bps entiers, les inconnues à NULL et les identités commerciale et technique séparées. Une description ou un nom de politique ne confirme jamais un débit.
- Tester toute nouvelle syntaxe sur une fixture fictive avec la référence constructeur. Incrémenter PARSER et documenter la réanalyse.
- Appliquer le périmètre géographique et les permissions distinctes à toute vue, actualisation ou extraction. Aucun droit commercial implicite.
