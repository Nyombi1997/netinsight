# Modèle de données

Toutes les dates sont enregistrées en UTC. Aucun contenu de
configuration, aucune variable Oxidized (`vars`) et aucun secret ne sont
enregistrés. Aucun objet importé n'est supprimé automatiquement.

```
Region 1─n Site 1─n Device n─1 DeviceType n─1 Manufacturer
                       │ 1
                       │ n (une seule active)
                 SourceMatch 1─1 OxidizedNode 1─n CollectionResult
                       (candidats n─n Device)   │ 1
                                                 │ n
                                  ConfigFile (renamed_from → ConfigFile)
                                     │ 1           │ 1
                                     │ n           │ n
                       GitCommit 1─n ConfigVersion  ChangeStatistic

SyncRun 1─n SyncStep        SyncAnomaly (→ Device, OxidizedNode, chemin Git)
SourceState (une ligne par source : fraîcheur, curseur Git)
```

## Application `devices`

### Region, Site, Manufacturer, DeviceType

Copies minimales des objets NetBox : `netbox_id` (unique quand il
existe), nom, slug, dates de première et dernière observation.
`Site.region` et `DeviceType.manufacturer` sont nullables (`SET_NULL`).

### Device — équipement consolidé

| Groupe | Champs |
|---|---|
| Identité | `netbox_id` (unique, nullable), `source_key` (unique, équipements connus uniquement d'Oxidized), `name` (**non unique**), `normalized_name` |
| NetBox | `primary_ip` (nullable), `site`, `device_type` (modèle matériel → constructeur), `role`, `platform`, `serial`, `netbox_status`, `netbox_status_label`, `netbox_last_updated` |
| Collecte | `collection_ip` (distincte de l'IP principale), `oxidized_model`, `collection_status`, `last_attempt_at`, `last_attempt_status`, `last_success_at` (dernière réussite connue), `last_collection_duration` |
| Git | `last_change_at`, `version_count`, `lines_added_total`, `lines_removed_total` |
| Présence | `in_netbox`, `in_oxidized`, `in_git`, `first_seen_at`, `last_seen_at`, `netbox_missing_since`, `archived_at` |
| Synthèse | `identification_status` (rapprochement), `status` (statut métier) |

Contraintes et index : contrainte `device_has_identity` (au moins
`netbox_id` ou `source_key`), index sur nom, nom normalisé, IP principale,
IP de collecte, série, statut, dernier changement, (site, statut),
(présence NetBox, statut). La région s'obtient par `site.region`.

Les champs Collecte et Git sont des **agrégats recalculés** à chaque
synchronisation à partir des tables sources ci-dessous ; ils servent aux
listes, filtres et tris.

## Application `integrations`

### OxidizedNode — source de collecte

`full_name` unique (`groupe/nom` ou nom), `name`, `normalized_name`,
`group`, `ip` (IP de collecte, nullable), `model`, présence
(`is_present`, `first_seen_at`, `last_seen_at`, `missing_since`) et état
de collecte (`collection_status`, `last_attempt_at`,
`last_attempt_status`, `last_success_at`, `last_failure_at`,
`last_duration`).

### CollectionResult — résultats des collectes

Une ligne par tentative observée : `attempt_at` (début, ou fin à défaut),
`started_at`, `ended_at`, `duration`, `raw_status`, `outcome`
(succès / échec / inconnu), `observed_at`. Unicité (`node`, `attempt_at`).

### SourceMatch — correspondances entre sources

Une ligne par nœud Oxidized (`OneToOne`) : `device` (nullable),
`candidates` (équipements candidats des cas ambigus), `method` (nom exact,
nom normalisé, nom et IP, IP seule, association précédente, manuelle,
aucune), `status` (automatique, contrôlée, avec anomalie, validation
manuelle, ambiguë, conflit, non référencé, manuelle), `is_active`,
`is_manual`, `detail`.
Contrainte `uniq_active_match_per_device` : un équipement n'a qu'une
seule correspondance active.

### SyncRun, SyncStep — exécutions des synchronisations

`SyncRun` : début, fin, durée (calculée), statut (en cours, réussie,
partielle, échouée, interrompue), sources, mode complet, déclenchement
(manuel, planifié, démonstration), `is_demo`, totaux (analysés, créés,
modifiés, inchangés), anomalies ouvertes, erreurs nettoyées.
`SyncStep` : mêmes compteurs par source, erreur nettoyée et `details`
(JSON sans secret). Les dry-run ne sont pas enregistrés.

### SyncAnomaly — anomalies

`fingerprint` unique (dédoublonnage), `kind`, `severity`, `stage`,
`message` (nettoyé), liens optionnels vers `device`, `node` et chemin Git,
`is_open`, `first_seen_at`, `last_seen_at`, `resolved_at`, `occurrences`,
`last_run`.

### SourceState

Une ligne par source : dernière tentative, dernière réussite, dernier
statut, dernière erreur, échecs consécutifs, `cursor` (dernier commit Git
importé).

## Application `configurations`

### GitCommit

`hash` (complet, unique), `committed_at`, `parent_hash`, `files_changed`,
`is_reachable` (faux après une réécriture de l'historique).

### ConfigFile

`path` unique, `node` (nœud Oxidized rattaché, nullable),
`renamed_from` (fichier d'origine d'un renommage), `is_present`,
`deleted_at`, premier et dernier commit, agrégats (versions, lignes).
`lineage()` renvoie le fichier et ses prédécesseurs.

### ConfigVersion — versions de configuration

Une ligne par fichier modifié dans un commit : `config_file`, `commit`,
`committed_at`, `change_type` (ajout, modification, suppression,
renommage), `lines_added`, `lines_removed`, `is_binary`,
`previous_path`, `previous_version`, `previous_commit_hash`.
Unicité (`config_file`, `commit`).

0.3.0 : `device` (équipement rattaché, renseigné par la synchronisation
à partir des correspondances, renommages inclus ; index
`version_device_date_idx`). Permissions `view_config_content`,
`compare_versions`, `search_config`. Le contenu n'est jamais stocké :
il est lu dans Git et masqué à la demande.

### ChangeStatistic — statistiques de changements

Agrégat quotidien par fichier (`day` dans le fuseau du portail) :
versions, lignes ajoutées, lignes supprimées. Unicité (`config_file`,
`day`). Données dérivées, recalculées à chaque synchronisation.

## Applications `accounts`, `core` et `audit` (0.3.0)

- `accounts.UserProfile` : fonction, régions et sites autorisés
  (périmètre ; vide = tout le parc). Permission `manage_users`.
  Profils = groupes Django `Lecteur`, `Ingénieur`, `Administrateur`.
- `core.PortalSetting` (ligne unique) : jours et horaires ouvrés,
  fenêtre de corrélation des attributions.
- `audit.AuditEvent` : journal immuable des actions (modèle, admin et
  déclencheur PostgreSQL). Utilisateur référencé sans contrainte de clé
  étrangère : la suppression d'un compte ne modifie pas le journal.
- `audit.LogSource`, `NetworkAccount`, `Operator`, `DeviceAccessEvent`
  (unicité `source` + `external_id`) : journaux d'accès aux équipements
  (préparés ; aucune source réelle raccordée).
- `audit.ChangeAttribution` (une par version) : niveau, méthode
  (automatique ou manuelle), intervenant, compte, source, éléments de
  justification, heure réelle d'intervention, événements liés.
- `audit.ChangeReview` (une par version) et `ChangeReviewTransition`
  (historique immuable) : justification et validation.
  Permissions `justify_change`, `validate_change`.
- `audit.MaintenanceWindow` : fenêtres par région, site ou tout le parc.
- Champ `is_demo` sur les données d'activité : jamais de mélange avec
  des données réelles.

## Migrations

| Migration | Contenu |
|---|---|
| `devices/0001_initial` | Region, Site, Manufacturer, DeviceType, Device |
| `integrations/0001_initial` | OxidizedNode, CollectionResult, SourceMatch, SourceState, SyncRun, SyncStep, SyncAnomaly |
| `configurations/0001_initial` | GitCommit, ConfigFile, ConfigVersion, ChangeStatistic |
| `devices/0002_alter_device_options` | Permission `export_devices` (aucun changement de table) |
| `configurations/0002_…` | `ConfigVersion.device` (nullable), index, permissions |
| `accounts/0001_initial` | UserProfile |
| `audit/0001_initial` | AuditEvent, LogSource, Operator, NetworkAccount, DeviceAccessEvent, ChangeAttribution, ChangeReview, ChangeReviewTransition, MaintenanceWindow |
| `audit/0002_auditevent_immutable` | Déclencheur PostgreSQL refusant UPDATE et DELETE sur le journal d'audit |
| `core/0001_initial` | PortalSetting |

Les migrations 0.1/0.2 créent uniquement de nouvelles tables. En 0.3.0,
seule `configurations_configversion` reçoit une colonne nullable et un
index (opération rapide) ; tout le reste crée de nouvelles tables. Les
groupes de profils sont créés après `migrate` (signal `post_migrate`).

## Administration Django

Tous les modèles ci-dessus sont visibles dans `/admin/` en **lecture
seule** (ajout, modification, suppression et actions refusés à tous, y
compris aux superutilisateurs). L'accès en lecture exige le statut
« équipe » et la permission Django « view » du modèle. Recherche par nom
et IP, filtres par statut, site, région, constructeur, présence ;
pagination de 50 lignes ; requêtes optimisées (`list_select_related`).

## Version 0.3.1

Aucun nouveau modèle ni migration. Le résumé et la chronologie sont
calculés à la demande. Les preuves utilisent les liens existants entre
attribution et événements. Une corrélation sans preuve ne renseigne pas
`intervention_at`. Les attributions manuelles sont conservées. La date
`GitCommit.imported_at` décrit l’import et `committed_at` la détection.

## Observation du dernier commit (audit.0003)

`CommitObservation` est reliée à une seule `ConfigVersion` et conserve la
source, le type de preuve, l’identifiant original validé, l’instant UTC,
la zone, le résultat de lecture et la date d’enregistrement. La version
porte la détection, le fichier, l’équipement et le commit Git. Un état
absent ou invalide n’enregistre aucune ligne source. La décision, son
origine et son niveau restent dans `ChangeAttribution`. Le compte normalisé
utilise `NetworkAccount`. Le booléen `Operator.suggested` distingue les noms
déduits des noms saisis. Aucun lien automatique vers les utilisateurs Django.

## Capacités

La migration capacities.0001_initial crée quatre tables indépendantes des sources.

| Modèle | Fonction | Protection |
| --- | --- | --- |
| Rule | Préfixe exact, catégorie et contrôles facultatifs | Préfixe unique, pas de code ni de regex utilisateur |
| Binding | Client et service sur une interface avec période de validité, rôle, référence, contrat, zone et vitesse | Clé étrangère protégée vers Device, index sur équipement et interface |
| Scan | Marqueur de traitement, version du parseur, avertissement et date de traitement | Une ligne par ConfigVersion |
| Point | Observation technique ou état d’un service, débit antérieur, débit retenu, variation, faits QoS sélectionnés | Unicité par scan et clé, index par clé et date décroissante, équipement et date |

La clé logique utilise l’identifiant validé. La clé technique est locale à un équipement et une interface. Les informations de version Git, déclaration équipement, attribution et revue restent dans leurs modèles d’origine. L’heure d’import Git est distincte de celle du traitement. L’heure de détection Oxidized n’est pas renseignée faute de lien fiable par version. Les nouveaux points conservent le nom du site et de la région au moment de la première analyse. Le recalcul conserve ces observations. Les points antérieurs sans instantané utilisent la géographie actuelle, sans historique NetBox reconstitué.

La reconstruction remplace uniquement les points calculés de chaque version dans une transaction. Elle préserve les associations et les règles. Les configurations ne sont pas enregistrées. Voir les [calculs](capacity-calculations.md).
