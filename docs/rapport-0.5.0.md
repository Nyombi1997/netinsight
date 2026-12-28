# NetInsight v0.5.0 · Gestion des capacités

## État de la livraison locale

Le module Django capacities est accessible à [l’adresse locale du portail](http://127.0.0.1:8095/capacites/). La migration capacities.0001_initial a été examinée puis appliquée uniquement à la base locale du portail. Elle crée Rule, Binding, Scan et Point. Les permissions des groupes standard ont été vérifiées avant migration. Aucun jeu de démonstration existant n’a été alimenté ou modifié. Les captures proviennent d’une base temporaire avec des valeurs fictives. La page locale peut donc être vide tant que des versions n’ont pas été analysées.

Aucune connexion aux équipements ni à la VM, aucune modification de NetBox, d’Oxidized ou de son dépôt Git. Aucun commit, tag, push ou déploiement.

## Fonctionnement vérifié

Le lecteur de configurations existant assure le masquage. Le parseur utilise les contextes et références QoS, puis le moteur valide les rattachements dans le temps. Les associations manuelles priment sur les candidats. Le moteur distingue entrée, sortie, CIR, PIR, vitesse administrative, référence physique et contrat. Le contrat de monitoring reste sans source réelle.

PostgreSQL conserve les points par version et les index de consultation. Les stocks reposent sur la dernière observation de chaque clé et les mouvements sur les différences confirmées. Le scénario A à E donne 900 Mbps au départ, 1 400 Mbps ajoutés, 300 Mbps retirés, +1 100 Mbps nets et 2 000 Mbps à la fin. Voir les [règles de calcul](capacity-calculations.md) et le [modèle](data-model.md).

L’interface propose indicateurs, répartition géographique, fiche filtrée par client, graphiques Chart.js locaux, tableau des mouvements, alertes et exports CSV et XLSX. Les changements de règles et les validations sont journalisés. L’accès au détail, aux identités, aux exports et à la gestion nécessite des [permissions explicites](permissions.md). Le comparateur exploite les points disponibles pour deux versions consécutives. La fiche intervenant réserve les agrégats aux interventions confirmées. Le journal distingue les autres niveaux d’attribution.

## Tests et mesures

- Exécution finale de `./scripts/test.sh --no-build` avec l’image locale existante. Les 372 tests ont réussi en 155,877 s, dont 33 nouveaux tests capacities. Les validations Compose, exclusions Git, contrôles Django et détection des migrations manquantes sont passés. Le contrôle Django conserve l’avertissement axes.W006 sur les paramètres de verrouillage existants. La politique de connexion n’a pas été modifiée.
- Le premier passage avait échoué sur l’absence d’identifiant de l’équipement fictif. La fixture a été corrigée. Les tests couvrent notamment conversion décimale, cas A à E, limites partagées, rapprochement ambigu, suspension, migration, doublons, unité de temps, reprise, périmètre de site, absence d’identité dans les vues restreintes, rapports, injections de formules et sessions.
- Mesure locale sur un équipement de test, 20 services symétriques par version et 300 versions horaires. Le lecteur simulé fournit des lignes fictives. L’analyse et l’écriture des 6 000 observations ont pris 4,350 s. Le rendu Django de la vue générale a pris 0,699 s. Mesure d’une exécution, hors coût du dépôt réel, chargement navigateur et concurrence. La consommation mémoire et la charge sur une VM à deux vCPU restent à mesurer.
- Compilation locale de Tailwind et des ressources par `npm run build`. Avertissement sur l’ancienneté de caniuse-lite. Vérification `git diff --check` sans erreur.
- Chrome sans interface, pages HTML rendues par Django sur base temporaire avec graphiques chargés. Largeurs 390, 768, 1 280 et 1 440 px. Préférence système sombre et anciennes clés de thème simulées. Mode clair exclusif, ancienne clé retirée, aucun débordement horizontal du document et premier lien accessible par Tab. Les captures ne valident pas un parcours clavier exhaustif ni le rafraîchissement de bout en bout sous charge.

[Vue générale](captures/v0.5.0/bureau.png) · [Tablette](captures/v0.5.0/tablette.png) · [Mobile](captures/v0.5.0/mobile.png) · [Client](captures/v0.5.0/client.png)

## Limites à prendre en compte

- Les [syntaxes reconnues](capacity-parsers.md) sont des sous-ensembles des familles Cisco IOS et IOS-XE, Junos et Huawei VRP. Les exemples unitaires ne certifient pas les équipements réels. Les valeurs issues de classes, sous-politiques, filtres ou comportements complexes nécessitent un contrôle humain. Aucune déduction automatique depuis un pourcentage, un nom de politique ou une ressemblance commerciale.
- Le repérage par description repose sur un préfixe et un identifiant simple. Aucun tenant NetBox ou identifiant de circuit supplémentaire n’est importé. Les migrations exigent une identité stable et des validités cohérentes. Un service sans validation reste à vérifier. La couverture ne permet pas de connaître les services absents des configurations.
- Les fenêtres utilisent l’heure Git. La date de détection Oxidized par version reste indisponible. Les anciennes régions ne sont pas reconstruites. Les débits EIR et garanties commerciales indépendantes ne sont pas extraits. Aucun chiffre de consommation n’est produit.
- Les alertes des points apparaissent dans la cloche et les rapports du module. Les avertissements de scan sont comptés à part. Les règles ne génèrent pas de nouvelles fiches SyncAnomaly. Le comparateur ne recalcule pas l’impact d’une plage arbitraire de commits. Le panneau Capacités se rafraîchit automatiquement, la fiche d’audit existante recalcule le résumé au chargement.
- Un changement de règle, d’association, de date ou de structure historique nécessite une réanalyse complète. La simulation et la reprise sont décrites dans le [guide](capacities.md). Le verrou empêche deux analyses simultanées. La reconstruction est atomique par version, une consultation en cours de reconstruction peut donc voir un historique partiellement recalculé.

## Validation future autorisée

1. Faire approuver les formats de descriptions, la nomenclature, les autorisations et le choix du point de référence avec les responsables réseau et métier.
2. Constituer un corpus anonymisé autorisé sur l’environnement prévu, sans copie de production vers le développement. Comparer manuellement des services réels avec les dossiers de référence, incluant secours, agrégats, policers partagés et deux extrémités.
3. Vérifier la migration puis exécuter `python manage.py backfill_capacities --dry-run`. Comparer les compteurs et les inconnues à l’inventaire attendu. Tester un équipement avec `--device NOM` avant généralisation.
4. Après autorisation, lancer `python manage.py backfill_capacities --batch 100`, contrôler les états initiaux et les variations, puis relancer pour vérifier l’idempotence. Utiliser `--rebuild` après correction des règles. Mesurer temps, mémoire et disponibilité du portail pendant le traitement.
5. Examiner les accès restreints, exports et journaux avec des comptes de chaque profil. Faire valider la couverture et les cas ambigus avant toute utilisation commerciale. Tout déploiement reste soumis à une demande distincte.
