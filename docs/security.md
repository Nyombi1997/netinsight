# Sécurité de NetInsight 0.3.3

## Sessions et accès

Le portail impose l’authentification et CSRF pour les écritures.
Minimum de 12 caractères à la validation des mots de passe. Sessions en
base, cookie HttpOnly, SameSite Lax, expiration à la fermeture du navigateur
et après 30 minutes sans requête active. Les GET automatiques du tableau
de bord et des notifications ne renouvellent pas une session inchangée.
Une autre requête authentifiée compte comme activité. Le navigateur
ne fournit aucune preuve de présence physique. Le suffixe local `_dev`
distingue les cookies de session et CSRF sur un même hôte.

Après cinq échecs par identifiant, Axes verrouille le compte pendant
15 minutes. Le succès réinitialise le compteur. La règle ne dépend
ni du navigateur ni du cookie. Le verrouillage par IP seule pourrait
couper l’accès de toute l’équipe NOC. L’avertissement axes.W006 reste
visible. Prévoir une limite de débit supplémentaire sur le proxy avec
un seuil compatible avec les IP partagées et une alerte multi-comptes.

## Traitement des configurations

Web lit les références accessibles en base. Les noms de fichiers et
les empreintes viennent du modèle. Le lecteur accepte des empreintes
complètes de 40 ou 64 caractères et des chemins relatifs de 500 caractères
au maximum. Git est exécuté sans shell avec délais, sans chargement
distant implicite. Les dépôts sont montés en lecture seule sans création
du chemin hôte. La synchronisation importe des métadonnées et statistiques.
Le lecteur ne reçoit aucun accès PostgreSQL.

Limites par document de 5 Mio, 200 000 lignes et 16 384 caractères par
ligne. Le lecteur isolé dispose de 512 Mio et de 64 processus au maximum.
Une commande de lecture est plafonnée à 30 secondes. Les limites par
commande se cumulent. Le délai Gunicorn du lecteur borne un traitement
trop long. Mesurer la mémoire sur les plus gros diffs avant ouverture.

Le moteur couvre les familles Cisco IOS, IOS-XE, ASA, SMB, JunOS, VRP,
RouterOS et conserve les règles FortiOS. Les tests utilisent des syntaxes
synthétiques, y compris les syntaxes partagées entre variantes Cisco.
Pour une directive sensible inconnue, masquer la ligne et ses suites
identifiées. Refuser le document entier si les délimiteurs sont ambigus,
le bloc incomplet, l’encodage douteux, une empreinte reconnue subsiste
ou une URL contient une autorité avec identifiant ou une requête suspecte.
Aucune dérogation de profil. En cas de refus, reproduire la syntaxe
avec une valeur inventée, ajouter un test puis une règle avant réouverture.

Git présélectionne des fichiers par texte fixe. Seules les lignes
masquées sont recherchées pour produire les extraits. Le web refiltre
les réponses du lecteur. Les deux diffs et leurs résumés utilisent les
documents masqués. Une modification de secret peut devenir invisible.
Les notifications et CSV ne transportent pas de configurations.
Les réponses dynamiques sont privées et non stockables. Ne pas mettre
en cache ces routes dans le proxy.

Limites intrinsèques des expressions régulières : un secret sans
mot-clé dans une description, une bannière, un script, un encodage
propriétaire ou des métadonnées peut échapper aux règles. Certaines
lignes légitimes seront masquées ou bloquées. Garder le lecteur désactivé
tant que les variantes déployées ne sont pas qualifiées. Les fichiers
bruts restent confinés à Git et à la mémoire du lecteur en production.

## Journalisation

Horodatage UTC, identité, rôle au moment de l’action, résultat et référence
quand disponibles. Connexion, échec, verrouillage et déconnexion passent
par les signaux. Les opérations sensibles exigent une trace avant
restitution. Une désactivation apparaît dans les états avant et après
de la modification du compte. Les recherches de configuration conservent
des métadonnées et une empreinte à clé, jamais le texte saisi.
Le journal ne conserve plus le User-Agent ni un préfixe de nom inconnu.
Les messages HTTP de sécurité sont réduits au statut. Ne pas journaliser
les corps, cookies, en-têtes d’autorisation ou paramètres au proxy.

Django Admin rend le journal et les transitions en lecture seule.
Le déclencheur PostgreSQL protège contre les modifications et suppressions
ordinaires. Le propriétaire et un administrateur PostgreSQL peuvent
altérer le schéma, désactiver le déclencheur ou restaurer une sauvegarde.
Prévoir un compte d’exécution à privilèges réduits, une copie externe
en écriture seule et une politique de rétention. Contrôler séparément
les tables techniques Axes et les actions hors portail.

## Construction et mises à jour

L’inventaire Python exact est dans `backend/requirements.lock`, issu
de l’image locale Python 3.13. Les contraintes de compatibilité restent
dans `requirements.txt`. Docker applique les contraintes, exécute
`pip check` et compare le gel complet au verrou. Pour une mise à jour,
résoudre les plages dans un environnement vierge de même plateforme,
examiner `pip freeze`, remplacer le verrou, reconstruire puis retester.
Une base hors ligne fournie par `--build-arg PORTAL_BASE=...` doit être
de confiance, contenir le compte portal, Git et les versions exactes.
Réserver cette substitution aux essais isolés. Les images de base et
paquets système restent à figer par digest ou dépôt daté.

Frontend vérifié avec Node 24.15.0 et npm 11.14.1. Le verrou
`frontend/package-lock.json` fixe Inter 5.3.2, Chart.js 4.6.3,
Lucide Static 0.468.0 et Tailwind 3.4.19. Utiliser `npm ci` dans
frontend sur une copie propre puis `./scripts/build-assets.sh`.
Pour actualiser, examiner les changements de manifeste et de verrou,
recompiler, contrôler les fichiers statiques et lancer `./scripts/test.sh`.
Aucune mise à niveau majeure incluse.

## Ressources et preuves Junos en 0.3.3

WhiteNoise précède les en-têtes privés de Django. Le stockage
`CompressedManifestStaticFilesStorage` conserve le manifeste, la compression
et le cache immutable des fichiers avec empreinte. Le tag intégré
`{% asset 'js/app.js' %}` ajoute la date de modification en nanosecondes
ou une empreinte SHA-256 tronquée si elle manque. Le cache par requête
évite de relire le sprite pour chaque icône. En production les noms collectés
sont aussi mémorisés par processus. Les paramètres et fragments sont conservés.
Une ressource inconnue utilise son URL simple et peut produire une 404.
Les pages HTML gardent `Cache-Control: private, no-store`. Le renouvellement
des données du tableau de bord reste géré par ses propres requêtes.

Le processus sync utilise GitBlobReader avec vérification du chemin, taille
maximale et délai. Le service web n’acquiert aucun montage. Seules des
métadonnées autorisées persistent. Aucun extrait ne doit servir de diagnostic.
Les identités sont des données personnelles. Le sélecteur et les fiches
respectent le périmètre des sites et régions. Le CSV protégé ajoute la source
et la date du commit sans nom ni adresse. Les lignes du comparateur passent
toujours par le masquage. Voir les [règles d’attribution](attribution.md).
