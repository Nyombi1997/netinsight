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

### ChangeStatistic — statistiques de changements

Agrégat quotidien par fichier (`day` dans le fuseau du portail) :
versions, lignes ajoutées, lignes supprimées. Unicité (`config_file`,
`day`). Données dérivées, recalculées à chaque synchronisation.

## Migrations

| Migration | Contenu |
|---|---|
| `devices/0001_initial` | Region, Site, Manufacturer, DeviceType, Device |
| `integrations/0001_initial` | OxidizedNode, CollectionResult, SourceMatch, SourceState, SyncRun, SyncStep, SyncAnomaly |
| `configurations/0001_initial` | GitCommit, ConfigFile, ConfigVersion, ChangeStatistic |

Elles créent uniquement de nouvelles tables (aucune table existante
modifiée). Ordre : `devices` → `integrations` → `configurations`.

## Administration Django

Tous les modèles ci-dessus sont visibles dans `/admin/` en **lecture
seule** (ajout, modification, suppression et actions refusés à tous, y
compris aux superutilisateurs). L'accès en lecture exige le statut
« équipe » et la permission Django « view » du modèle. Recherche par nom
et IP, filtres par statut, site, région, constructeur, présence ;
pagination de 50 lignes ; requêtes optimisées (`list_select_related`).
