# NetInsight 0.4.0 — fonctionnalités

Le moteur de synchronisation est décrit dans [synchronisation.md](synchronisation.md),
les modèles dans [data-model.md](data-model.md).

## Interface

- Identité « NetInsight by Liquid IT » ; noms techniques inchangés.
- Navigation latérale rétractable selon les permissions. Les connexions
  réseau sont sous Intervenants, les connexions au portail sous Audit.
  Le profil est au bas du menu. Échap ferme le volet mobile.
- Ctrl + K ouvre la recherche. Les formulaires de liste regroupent les
  filtres sous un bouton et proposent de retirer les critères actifs.
  Les liens de pagination conservent les paramètres de recherche.
- Recherche globale (équipement, IP, numéro de série, site, région),
  notifications calculées en direct (sauvegardes en échec, jamais
  sauvegardés, anomalies, sources en erreur, justifications à valider),
  menu du profil, déconnexion.
- Mode clair exclusif sur tout le portail et dans l’administration Django.
- Ressources 100 % locales : Tailwind compilé (`frontend/`), police
  Inter, Chart.js, sprite d'icônes Lucide limité aux icônes utilisées.
  Aucun CDN, aucun emoji.
- Content-Security-Policy sans script en ligne : les données des
  graphiques sont transmises par `json_script`.
- Chaque graphique propose une vue « Tableau » (accessibilité,
  daltonisme) ; légendes systématiques.
- Architecture extensible : `core/navigation.py` déclare les sections et
  un registre `MODULES` pour les futurs modules départementaux
  (Commercial, Finance, NOC, SOC…). Les sections sans page autorisée
  sont masquées ; aucun menu vide n'est affiché.

## Profils et permissions

| Fonction | Lecteur | Ingénieur | Administrateur |
|---|:-:|:-:|:-:|
| Tableau de bord, inventaire, sauvegardes, anomalies, zones | oui | oui | oui |
| Journal des changements (métadonnées) | oui | oui | oui |
| Configuration masquée, historique, comparaison | — | oui | oui |
| Recherche dans les configurations | — | oui | oui |
| Export CSV de l'inventaire | — | oui | oui |
| Justifier un changement | — | oui | oui |
| Intervenants, connexions réseau aux équipements | — | oui | oui |
| Valider / rejeter une justification | — | — | oui |
| Fenêtres de maintenance (modification) | — | — | oui |
| Comptes, profils, journal d'audit, connexions au portail, paramètres | — | — | oui |

- Groupes Django `Lecteur`, `Ingénieur`, `Administrateur` créés et
  mis à jour par `python manage.py init_roles` (idempotent, également
  exécuté après chaque `migrate`). Les superutilisateurs ne sont pas
  modifiés et disposent de tous les droits.
- Contrôles côté serveur sur chaque vue (`core.permissions.require_perm`) ;
  chaque refus est journalisé (`access_denied`).
- Périmètre optionnel par compte (`UserProfile.allowed_regions` /
  `allowed_sites`) : sans sélection, tout le parc. Il s'applique aux
  équipements, changements, configurations, recherches et exports.
- Un administrateur ne peut ni se désactiver ni retirer son propre
  profil ; un administrateur non superutilisateur ne modifie pas un
  superutilisateur ; il ne peut pas valider sa propre justification.

Les appels automatiques du tableau de bord et des notifications ne
renouvellent pas la session. Une navigation authentifiée ordinaire
renouvelle le délai de 30 minutes. La rédaction du journal conditionne
la restitution des configurations, différences, recherches et exports.
Les déclarations, décisions et changements de profil effectués dans
NetInsight sont annulés si leur événement ne peut pas être enregistré.

## Tableau de bord

- Bandeau : dernière synchronisation, état NetBox / Oxidized / Git,
  indication du mode démonstration, actualisation manuelle et
  automatique (120 s, sans recharger la page, `/api/tableau-de-bord/`).
- Filtres : période (aujourd'hui, 24 h, 7, 30, 90 jours, 12 mois, tout,
  personnalisée), région, site, constructeur, équipement. Les filtres
  sont conservés dans l'URL et transmis aux listes ouvertes depuis les
  indicateurs.
- La période initiale couvre les 30 derniers jours. Le bouton Filtres ouvre
  les sélecteurs du parc. La période porte sur l'activité historique.
  Le parc, les anomalies ouvertes et le dernier résultat des collectes
  décrivent l'état actuel. Les indicateurs 24 h et 7 jours gardent leur durée.
- L'anneau des collectes calcule le taux Oxidized à deux décimales.
  Le graphique des statuts consolidés inclut les non supervisés.
  Les jours ouvrés et les minutes limites des horaires sont pris en
  compte dans les séries horaires et dans le journal.
- Douze indicateurs cliquables, tous calculés en base (agrégations
  PostgreSQL) : aucun n'est codé en dur.
  La ligne principale contient Équipements, Sites, Supervisés, Taux de
  réussite et Anomalies. Le bouton d’information détaille les réussites
  et les échecs. Ouvrir l’état sous le titre pour consulter chaque source.
  La courbe est suivie des derniers changements. Cliquer sur la date pour
  ouvrir le détail autorisé. Les analyses complémentaires rassemblent
  les autres séries et indicateurs. Au-delà de 370 jours d’écart entre les dates,
  la courbe regroupe les changements par mois sans tronquer la série.
- Cohérence métier :
  - « Dernières collectes réussies / en échec » = dernier résultat des
    sources Oxidized (37 / 2 dans la démonstration) ;
  - statut consolidé « Succès » d'un équipement = collecte réussie ET
    correspondance fiable avec NetBox (34 dans la démonstration ; les
    correspondances à vérifier et le nœud non référencé ont un statut
    distinct) ;
  - taux de réussite = succès / résultats Oxidized connus ;
  - un équipement non supervisé n'est jamais compté comme un échec.
- Graphiques : changements par jour, collectes par période, statuts des
  sauvegardes, top 10 des équipements modifiés, par constructeur, site et
  région, heures (ouvrées / hors horaires), jours de la semaine.
- Tableaux : derniers changements, dernières sauvegardes en échec,
  dernières anomalies, activité récente.

### Précisions sur les statistiques 0.3.1

Les valeurs instantanées proviennent du dernier inventaire importé. Sans
première synchronisation réussie de la source concernée, la carte indique
« Indisponible ». Après un incident, la dernière donnée connue peut rester
visible avec l’état de la source. Un filtre de parc exclut les nœuds sans
association. Le détail distingue les équipements dont au moins une version
Git accessible dans l’historique est autre qu’une suppression. Ce décompte
ne garantit pas que le lecteur de contenu est connecté.

Le taux Oxidized divise les succès par les succès et échecs connus. La
couverture NetBox divise les équipements NetBox actifs supervisés par tous
les équipements NetBox actifs. La couverture par zone utilise le parc actif
de la zone. Les pourcentages des secteurs utilisent le total du graphique.
Un dénominateur nul ne permet pas de calculer un taux.

Les intervalles incluent leur début et excluent leur fin. Le jour local et
les 24 heures glissantes utilisent des heures civiles, donc jusqu’à 25
points avec deux fractions d’heure aux extrémités. Les fenêtres de 7 et
30 jours sont journalières. Sur 90 jours, chaque intervalle commence à la date
affichée et regroupe sept dates locales au maximum. Les 12 mois incluent
le mois en cours et les onze précédents. Les regroupements suivent
Africa/Kinshasa. Graphiques et tableaux partagent les mêmes agrégats.

Les liens d’activité utilisent la date de détection Git. Les interventions
hors horaires exigent une heure réelle confirmée en dehors des plages du
portail. Les intervenants actifs sont les personnes distinctes confirmées,
le lien présente les changements correspondants. « Sans justification »
regroupe les versions sans dossier et celles à justifier. « Sans attribution »
regroupe les absences de dossier et le niveau non identifié si une source
est active. Les cas à vérifier restent séparés. Ces catégories se recoupent.

## Équipements

La vue générale affiche une chronologie filtrable des 50 événements les
plus récents du type demandé, limitée aux catégories autorisées. Les
tentatives sont datées par Oxidized, les changements par Git et les étapes
de validation par le portail. La fiche intervenant distingue la détection
des changements et leur heure réelle. Ses graphiques de changements sont
limités aux confirmations. Les connexions disposent de leur propre série.


- Inventaire avec recherche dynamique après 350 ms de pause, recherche (nom, IP, numéro de série), filtres combinables
  (région, site, constructeur, modèle, rôle, statut, supervision,
  dernière collecte, jamais sauvegardés, archivés), tri par colonne,
  pagination serveur (25 / 50 / 100), sélection des colonnes visibles
  (mémorisée dans le navigateur), export CSV (profil Ingénieur et plus,
  journalisé, protégé contre l'injection de formules).
- Fiche équipement à onglets : vue générale (données NetBox, Oxidized,
  Git ; toute valeur absente est signalée, jamais inventée ; graphiques
  propres à l'équipement), configuration actuelle, historique des
  versions, comparaison, sauvegardes, changements, connexions réseau,
  intervenants, anomalies.
- Sauvegardes : dernier résultat de chaque source Oxidized.
- Anomalies : anomalies de synchronisation ouvertes ou résolues.
- Analyse par zone : régions puis sites puis équipements puis
  historique ; graphiques comparatifs ; zones triées par échecs puis
  changements. Les POP et coordonnées ne sont pas disponibles dans les
  sources : aucune valeur n'est inventée.

## Journal des changements

- Une ligne par équipement et par commit Git (`ConfigVersion` rattachée
  à un équipement). Le nombre de commits est affiché séparément.
- Date de détection (commit Oxidized) en Africa/Kinshasa, secondes dans
  la vue détaillée, valeur UTC stockée rappelée. L'heure réelle
  d'intervention suppose une attribution confirmée et horodatée.
- Filtres : période, heure, équipement, site, région, constructeur,
  intervenant, statut de justification, attribution, type,
  hors horaires (détection ou intervention).
- Horaires ouvrés configurables (Administration > Paramètres).

Les filtres avancés incluent le modèle et les changements sans ticket.
Les étiquettes retirent un critère en conservant les autres dans l’URL.
Le CSV du journal respecte le tri et les filtres. Il exige les permissions
de lecture du journal et des attributions ainsi que celle d’export du parc.
L’export est audité et protège les cellules contre les formules.

## Comparateur de configurations

Le résumé analyse les lignes déjà masquées du diff. Il reconnaît un
sous-ensemble de directives IOS, notamment VLAN, interface, débit,
description, état administratif, route, ACL et authentification.
Seules des directives uniques d’une même interface indentée sont
rapprochées. Une suppression de directive ne permet pas de déduire un
état par défaut. Les autres ajouts et retraits restent distincts. Les
syntaxes inconnues sont signalées comme non classifiées. Une valeur
secrète remplacée par le même masque reste invisible au comparateur.


- Comparaison automatique avec la version précédente (renommages inclus)
  ou de deux versions quelconques du même équipement ; la plus ancienne
  est toujours à gauche.
- Côte à côte ou unifié, numéros de lignes, défilement synchronisé
  (les deux versions partagent chaque ligne de tableau), fonds rouge et
  vert, portions modifiées surlignées, navigation entre blocs (boutons,
  touches n / p), recherche, repli des lignes inchangées, plein écran,
  nombre de lignes ajoutées et supprimées.
- En-tête : équipement, site, région, date et commit de chaque version,
  attribution et justification.
- Première version : message explicite, lien vers son contenu.

### Sécurité des contenus

1. Le navigateur ne fournit qu'un identifiant de version ; le hash et le
   chemin proviennent toujours de la base. Hash et chemin sont validés
   (`gitreader.validate_ref`, `is_valid_path`) avant tout appel à Git.
2. Le contenu est masqué côté serveur avant comparaison, affichage ou
   recherche (`configurations/masking.py`) : mots de passe, `secret`,
   clés (TACACS+, RADIUS, OSPF, BGP, NTP, IKE…), communautés SNMP,
   syntaxes Cisco, Juniper, Huawei, MikroTik et FortiOS, blocs PEM,
   certificats et `key-string` multilignes. Le nombre de lignes est
   conservé.
3. Restitution bloquée (aucun contenu affiché) si un format sensible
   n'est pas reconnu : hash `$1$`/`$5$`/`$6$`/`$8$`/`$9$` résiduel,
   chaîne chiffrée Huawei, bloc non terminé, contenu binaire ou trop
   volumineux.
4. Pages non mises en cache (`Cache-Control: no-store`) ; consultation
   et comparaison journalisées (identifiants de version uniquement).
5. Modes de lecture (`CONFIG_READER_MODE`) :
   - `disabled` : défaut en production ;
   - `local` : dépôt monté en lecture seule dans le conteneur web
     (développement, démonstration) ;
   - `remote` : service interne `config-reader` (WSGI sans Django ni
     base, jeton partagé, aucun port publié) : seul ce service monte le
     dépôt Git ; le service web ne reçoit aucun secret de connecteur.
6. Aucune restauration vers les équipements n'existe.

## Services clients

Menu Équipements > Services clients (tout le périmètre) et onglet « Services
clients » de la fiche équipement. Droit requis : `view_config_content`.

- `configurations/services.py` lit les lignes **déjà masquées** : ports,
  unités, états, VLAN, descriptions et limites de débit. Syntaxes : Junos
  (hiérarchique et `set`), Cisco IOS / IOS-XE / IOS-XR, Huawei VRP.
- Description attendue : `{CLIENT |cid=LCD00001234|Mbps=20|loc=SITE|note=DIA}`.
  Une description libre est listée avec le contrôle « non structurée », sauf
  si elle contient un mot d'infrastructure (lien, trunk, uplink, core…).
- Limite : la définition du policer ou de la policy-map prime sur le débit
  écrit dans son nom. Une limite ambiguë est signalée « Débit illisible ».
- Contrôles sur les services actifs : CID absent, invalide ou répété, débit
  vendu absent, limite absente ou différente de plus de 10 %, type ou site
  absent. Un CID répété peut être légitime (deux extrémités d'un L2VPN).
- Le comparateur ajoute « Services clients concernés » : service nouveau,
  retiré, déplacé, désactivé ou réactivé, et valeurs avant / après.
- Pour Junos hiérarchique et Cisco IOS / IOS-XE, « Ce qui a changé » (`configurations/insights.py`)
  traduit les écarts : agent du dernier commit, capacités (bande passante,
  policers), liaisons (métriques IS-IS / OSPF, agrégats, BGP, circuits L2),
  comptes locaux, TACACS+ / RADIUS, règles de filtrage et matériel. Pour
  Cisco s'ajoutent AAA, lignes vty, négociation, MTU, et l'indication d'une
  modification non enregistrée en NVRAM. Le reste
  est compté par section dans « Autres ».
- Rien n'est écrit en base. L'analyse reste une heure en mémoire de chaque
  processus web. La lecture s'arrête après `CONFIG_SEARCH_TIMEOUT` secondes :
  la page indique les équipements restants, à lire en rechargeant.
- La recherche passe par POST : aucun nom de client dans les URL. Chaque
  consultation est journalisée sans nom de client.
- Limites : « Actif » signifie configuré et non désactivé. Le trafic, les
  contrats et la facturation ne sont pas mesurés. Les groupes Junos
  (`apply-groups`) et les systèmes logiques ne sont pas interprétés.

## Recherche dans les configurations

- Types : texte libre, adresse IP (correspondance exacte), client (nom
  ou référence), VLAN (1–4094), interface, description.
- Recherche sur la dernière version importée (curseur Git enregistré par
  la synchronisation), limitée aux équipements du périmètre du compte.
- Les secrets sont masqués avant la comparaison : ils ne peuvent ni être
  trouvés ni apparaître dans les extraits.
- Limites : `CONFIG_SEARCH_MAX_RESULTS` lignes, `CONFIG_SEARCH_TIMEOUT`
  secondes ; résultats signalés comme tronqués au-delà.
- Les deux recherches passent par POST avec CSRF. Le terme de recherche
  de configuration est fourni à Git sur son entrée standard et ne
  réapparaît pas dans le formulaire. Les liens GET contenant `q` ne
  déclenchent plus ces recherches. Les filtres d'inventaire restent en GET.
- Journalisation : type de recherche, longueur du terme, nombre de
  résultats et empreinte HMAC ; jamais le terme en clair.

## Connexions au portail (fonctionnel)

Journal `AuditEvent` : connexion réussie, échouée, déconnexion,
verrouillage, consultation d'une configuration, d'un diff, recherche,
export, création et modification de compte, changement de profil,
changement et réinitialisation de mot de passe, justification,
décision, paramètres, fenêtres de maintenance, accès refusés.

- Identifiant, profil, adresse IP (en-tête `X-Forwarded-For` utilisé
  uniquement avec `AUDIT_TRUSTED_PROXY_COUNT` > 0), navigateur, objet.
- Identifiant inconnu lors d'un échec : seule une forme tronquée est
  conservée (un mot de passe saisi par erreur dans le champ identifiant
  n'est pas enregistré).
- Jamais de mot de passe, jeton ou terme de recherche.
- Immuable : refus de modification et de suppression dans Django
  (modèle et administration) et dans PostgreSQL (déclencheur
  `audit_auditevent_immutable`).

## Connexions aux équipements et intervenants (préparé)

- Modèles : `LogSource` (Syslog, TACACS+, RADIUS, autre),
  `NetworkAccount` (comptes personnels), `Operator` (intervenant),
  `DeviceAccessEvent` (connexion, échec, déconnexion, commande de
  configuration), `ChangeAttribution`.
- **Aucune source n'est raccordée** : aucun collecteur Syslog, TACACS+
  ou RADIUS n'est implémenté. Sans source active, l'interface affiche
  « Source de journalisation non configurée ».
- Corrélation (`audit/attribution.py`) dans une fenêtre configurable
  avant la détection :
  - **Confirmée** exige une preuve directe. Le générateur relie un événement
    au fichier et au commit exacts sur le bon équipement. Aucune commande
    générique réelle ne suffit à confirmer un changement.
  - **Corrélée** qualifie une session ou des commandes d’un seul compte
    sans preuve directe. L’heure d’intervention reste inconnue.
  - **À vérifier** : plusieurs comptes candidats ;
  - **Non identifiée** : sources actives, aucun événement.
  Chaque attribution conserve la source et les éléments de
  justification. Les attributions manuelles ne sont jamais écrasées.
- Ne sont jamais utilisés : l'auteur des commits Git Oxidized, le
  dernier utilisateur connecté au portail.
- Le journal `/connexions-reseau/` se filtre par période, équipement,
  agent, région, site, source et événement. Les compteurs par type
  précèdent le filtre événement. Le périmètre du compte est appliqué
  avant les agrégations. La fiche d’un intervenant permet de parcourir
  séparément ses événements, ses changements, son parc et ses décisions.
- Page Intervenants : filtres (agent, équipe, période, équipement, site,
  région), indicateurs, classements, activité par heure et par jour,
  fiche individuelle. Les données incertaines sont séparées des données
  confirmées. Le décompte distinct des sites et équipements réunit
  connexions et changements. Un compte absent ou contradictoire ne
  permet pas de confirmation. Aucun score de performance n'est calculé.

## Audit et conformité

- Changements à justifier : référence de ticket (saisie manuelle),
  description, date prévue, déclarant, validation par un autre
  utilisateur habilité, historique immuable des statuts.
- Statuts : À justifier, En attente de validation, Validé, Rejeté
  (commentaire obligatoire), Hors fenêtre, Non applicable ; réouverture
  possible par un validateur.
- Fenêtres de maintenance par région, site ou tout le parc (jours,
  horaires, fenêtres de nuit, période de validité). La fiche d'un
  changement distingue la détection hors fenêtre de l'intervention
  réelle hors fenêtre (connue seulement avec une attribution horodatée).
- Jira : non intégré ; `ChangeReview.ticket_system` vaut `manual` et
  prépare une future intégration, aucune connexion n'est simulée.
- Le contrat des contrôles se trouve dans `audit/compliance.py`. Un
  contrôle versionné reçoit uniquement des lignes déjà masquées et
  retourne un verdict fermé. Une lecture bloquée donne un résultat
  indéterminé. Aucune règle de conformité ni aucun score actif.

## Administration

- Utilisateurs : liste filtrable, création, modification (profil,
  fonction, périmètre, activation), réinitialisation du mot de passe,
  activité d'un compte.
- Journal d'audit et connexions au portail (lecture seule).
- Synchronisations : exécutions, étapes, erreurs (consultation ; aucun
  déclenchement depuis le web).
- Paramètres : jours et horaires ouvrés, fenêtre de corrélation.
- Django Admin reste disponible (« Administration technique »,
  comptes `is_staff`), en lecture seule pour les données importées et le
  journal d'audit.

## Mode démonstration

Voir [demo.md](demo.md) : agents fictifs, journaux d'accès fictifs,
attributions de tous niveaux, justifications de tous statuts, une
fenêtre de maintenance nocturne fictive. Les connexions au portail ne
sont jamais simulées.

## Limites connues

- Sources d'accès aux équipements non raccordées (voir ci-dessus).
- Le rattachement des versions aux équipements
  (`ConfigVersion.device`) est calculé par la synchronisation : après
  la migration `configurations.0002`, il faut une synchronisation pour
  qu'il soit renseigné.
- La recherche lit les fichiers au moment de la requête (pas d'index) :
  les délais sont bornés, mais un parc très volumineux peut nécessiter
  un index masqué ultérieur.
- Masquage par règles : un format propriétaire non prévu qui ne
  ressemble à aucun motif connu ne peut pas être détecté. Les formats
  chiffrés connus sont bloqués par défaut. Les règles doivent être
  vérifiées sur des configurations réelles (anonymisées) avant
  l'ouverture aux ingénieurs.
- Le comparateur charge les deux versions complètes : prévu pour des
  configurations de quelques dizaines de milliers de lignes au plus
  (limite de 5 Mo par version).
- Notifications calculées à la demande (pas de push en temps réel).
- Carte géographique et POP : non disponibles dans les sources.

## Parcours Junos en 0.3.3

Dans le journal, ouvrir les filtres avancés, choisir la source « Dernier
commit Junos » et le niveau « Dernier commit équipement identifié ». Le
détail dépliable au clavier montre le compte, l’heure locale, la détection
et le délai. La présence d’un compte ne confirme aucune modification précise.
[Les règles](attribution.md) précisent comment lire les conflits.

Ouvrir le nom de l’intervenant pour consulter ses comptes et sa répartition
horaire. Les compteurs Junos et les graphiques des confirmations sont séparés.
Dans l’historique, sélectionner une région puis un site pour affiner la liste.
Ouvrir un équipement puis ses versions et « Comparer ». Depuis la fiche
équipement, l’onglet Intervenants permet de revenir au profil.
Le comparateur garde les totaux sur le contenu masqué et calcule un second
écart en retirant la première ligne quand les deux en-têtes sont reconnus.
« Métadonnée seule » ne permet aucune conclusion sur les valeurs masquées.

Le chargement d’une page récupère ses nouvelles ressources avec une URL
versionnée. Le tableau de bord continue son actualisation métier indépendante.
Un onglet déjà ouvert doit être rechargé normalement pour recevoir le nouveau code.
